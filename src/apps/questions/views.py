from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from utils.enums import Status
from utils.pagination import StandardResultsSetPagination
from .evidence import EvidenceDecisionSerializer, EvidenceSerializer, ExplanationSerializer
from .filters import QuestionFilter
from .submissions import QuestionSubmissionSerializer, SubmissionEditSerializer
from .models import Alternative, CorrectAnswersSources, Question
from .permissions import CanEditAlternative
from .schema import (
    alternative_schema,
    pending_questions_schema,
    question_schema,
    review_questions_schema,
)
from .serializers import AlternativeSerializer, QuestionSerializer, ReviewQuestionSerializer, check_format


@question_schema
class QuestionViewSet(ModelViewSet):
    queryset = Question.objects.filter(status=Status.APPROVED).order_by("id")
    serializer_class = QuestionSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = QuestionFilter
    http_method_names = ["get", "post"]

    def get_serializer_class(self):
        if self.action == "create":
            return QuestionSubmissionSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        serializer.save(submitted_by=self.request.user, status=Status.PENDING)


class MySubmissionsViewSet(ModelViewSet):
    """Submissões do próprio usuário. Somente pendências podem ser editadas ou excluídas."""

    queryset = Question.objects.all().order_by("id")
    serializer_class = QuestionSerializer
    pagination_class = StandardResultsSetPagination
    http_method_names = ["get", "put", "patch", "delete"]

    def get_serializer_class(self):
        if self.action in ("partial_update", "update"):
            return SubmissionEditSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        owned = self.queryset.filter(submitted_by=self.request.user)
        if self.action in ("list", "retrieve"):
            return owned.prefetch_related("alternatives")
        return owned.filter(status=Status.PENDING)

    @extend_schema(responses=QuestionSerializer)
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @extend_schema(responses=QuestionSerializer)
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    @transaction.atomic
    def perform_destroy(self, instance):
        pending = get_object_or_404(self.get_queryset().select_for_update(), pk=instance.pk)
        pending.delete()


@pending_questions_schema
class PendingQuestionsViewSet(MySubmissionsViewSet):
    def get_queryset(self):
        return super().get_queryset().filter(status=Status.PENDING)


@review_questions_schema
class ReviewQuestionsViewSet(ModelViewSet):
    queryset = Question.objects.all().order_by("id")
    serializer_class = ReviewQuestionSerializer
    permission_classes = [IsAdminUser]
    pagination_class = StandardResultsSetPagination
    http_method_names = ["get", "put", "patch"]

    def get_queryset(self):
        return self.queryset.filter(status=Status.PENDING)


@alternative_schema
class AlternativeViewSet(ModelViewSet):
    permission_classes = [IsAuthenticated, CanEditAlternative]
    serializer_class = AlternativeSerializer
    http_method_names = ["post", "put", "delete", "patch"]
    queryset = Alternative.objects.all()

    @transaction.atomic
    def perform_destroy(self, instance):
        question = get_object_or_404(Question.objects.select_for_update(), pk=instance.question_id)
        instance.question = question
        self.check_object_permissions(self.request, instance)
        instance.delete()
        check_format(question)

    @extend_schema(
        request=ExplanationSerializer, responses=ExplanationSerializer,
        summary="Publicar justificativa textual ou removê-la com texto vazio",
    )
    @action(detail=True, methods=["put"], permission_classes=[IsAdminUser])
    @transaction.atomic
    def explanation(self, request, pk=None):
        serializer = ExplanationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(Alternative.objects.select_for_update(), pk=pk)
        item.explanation = serializer.validated_data["explanation"]
        item.explanation_by = request.user if item.explanation else None
        item.explanation_at = timezone.now() if item.explanation else None
        item.save(update_fields=["explanation", "explanation_by", "explanation_at"])
        return Response(serializer.data)


class CorrectAnswersSourcesViewSet(ModelViewSet):
    """Evidências privadas. Estudantes acessam seus envios em questões próprias pendentes."""

    serializer_class = EvidenceSerializer
    http_method_names = ["get", "post", "put", "delete", "patch"]

    def get_queryset(self):
        sources = CorrectAnswersSources.objects.order_by("pk")
        if self.action != "image":
            sources = sources.defer("image")
        question_id = self.request.query_params.get("question_id")
        if question_id is not None:
            if not question_id.isdecimal() or len(question_id) > 19:
                return sources.none()
            sources = sources.filter(alternative__question_id=question_id)
        elif self.action == "list":
            return sources.none()
        if getattr(self, "swagger_fake_view", False):
            return sources.none()
        user = self.request.user
        if not user.is_staff:
            sources = sources.filter(
                submitted_by=user,
                alternative__question__submitted_by=user,
                alternative__question__status=Status.PENDING,
            )
        if self.action in {"update", "partial_update", "destroy", "review"}:
            return sources.select_for_update()
        return sources

    @extend_schema(parameters=[OpenApiParameter("question_id", int, required=True)])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @extend_schema(request=EvidenceDecisionSerializer, responses=EvidenceSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAdminUser])
    @transaction.atomic
    def review(self, request, pk=None):
        decision = EvidenceDecisionSerializer(data=request.data)
        decision.is_valid(raise_exception=True)
        evidence = self.get_object()
        evidence.status = decision.validated_data["status"]
        evidence.reviewed_by = request.user
        evidence.reviewed_at = timezone.now()
        evidence.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        return Response(self.get_serializer(evidence).data)

    @extend_schema(
        summary="Baixar imagem privada de uma evidência",
        responses={(200, "image/*"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"])
    def image(self, request, pk=None):
        evidence = self.get_object()
        if not evidence.image:
            raise Http404
        response = HttpResponse(bytes(evidence.image), content_type=evidence.image_type)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
