from django.db import transaction
from django.db.models import Prefetch, Q, prefetch_related_objects
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.mixins import DestroyModelMixin, UpdateModelMixin
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from utils.enums import Level, QuestionType, Status, Track
from utils.errors import GenericError
from utils.pagination import StandardResultsSetPagination

from .evidence import EvidenceDecisionSerializer, EvidenceSerializer, ExplanationSerializer
from .filters import QuestionFilter
from .models import Alternative, CorrectAnswersSources, Question, QuestionReport
from .permissions import CanConsultQuestions, CanEditAlternative
from .reports import ReportSerializer, ReportSubmissionSerializer, ResolutionSerializer
from .reviews import (
    IMPORTED_CORRECTIONS,
    Action,
    DuplicateSerializer,
    FeedbackSerializer,
    RejectionSerializer,
    ReviewDetailSerializer,
    ReviewHistorySerializer,
    SubmissionHistorySerializer,
    archive_locked,
    transition,
)
from .schema import (
    alternative_schema,
    pending_questions_schema,
    question_schema,
    review_questions_schema,
)
from .serializers import (
    AlternativeSerializer,
    ConsultationMetadataSerializer,
    ConsultationSerializer,
    QuestionSerializer,
    ReviewQuestionSerializer,
    check_format,
    remove_option,
)
from .submissions import (
    QuestionSubmissionSerializer,
    ReviewEditSerializer,
    SubmissionEditSerializer,
)
from .versions import publish_locked


@question_schema
class QuestionViewSet(ModelViewSet):
    queryset = (
        Question.objects.filter(status=Status.APPROVED)
        .select_related("current_version")
        .order_by("id")
    )
    serializer_class = ConsultationSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = QuestionFilter
    http_method_names = ["get", "post"]

    def paginate_queryset(self, queryset):
        page = super().paginate_queryset(queryset)
        if page is not None:
            prefetch_related_objects(
                [q for q in page if q.current_version_id is None], "alternatives"
            )
        return page

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), CanConsultQuestions()]
        return super().get_permissions()

    @extend_schema(
        summary="Valores dos filtros de consulta", responses=ConsultationMetadataSerializer
    )
    @action(
        detail=False,
        methods=["get"],
        url_path="metadata",
        url_name="metadata",
        filter_backends=[],
        pagination_class=None,
    )
    def filter_metadata(self, request):
        return Response(
            {
                "tracks": Track.values,
                "levels": Level.values,
                "question_types": QuestionType.values,
            }
        )

    def get_serializer_class(self):
        if self.action == "create":
            return QuestionSubmissionSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        serializer.save(submitted_by=self.request.user, status=Status.PENDING)

    @extend_schema(responses={201: ReportSubmissionSerializer, 409: OpenApiTypes.OBJECT})
    @action(
        detail=True,
        methods=["post"],
        serializer_class=ReportSubmissionSerializer,
        filter_backends=[],
    )
    def report(self, request, pk=None):
        """Denunciar uma questão aprovada."""
        question = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report, created = QuestionReport.objects.get_or_create(
            question=question,
            reported_by=request.user,
            status=QuestionReport.State.PENDING,
            defaults=serializer.validated_data,
        )
        if not created:
            raise GenericError(
                409, "Você já tem uma denúncia pendente nesta questão.", "report_conflict"
            )
        return Response(self.get_serializer(report).data, status=201)


class QuestionReportViewSet(ReadOnlyModelViewSet):
    """Fila administrativa de denúncias. Por padrão, lista apenas pendências."""

    queryset = QuestionReport.objects.order_by("created_at", "pk")
    serializer_class = ReportSerializer
    permission_classes = [IsAdminUser, CanConsultQuestions]
    pagination_class = StandardResultsSetPagination

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=QuestionReport.State.values, default="pending"),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list":
            state = self.request.query_params.get("status", QuestionReport.State.PENDING)
            if state not in QuestionReport.State.values:
                raise ValidationError({"status": "Estado de denúncia inválido."})
            return queryset.filter(status=state)
        if self.action == "resolve":
            return queryset.select_for_update()
        return queryset

    @extend_schema(
        request=ResolutionSerializer, responses={200: ReportSerializer, 409: OpenApiTypes.OBJECT}
    )
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def resolve(self, request, pk=None):
        """Encerrar uma denúncia sem alterar a questão."""
        report = self.get_object()
        if report.status != QuestionReport.State.PENDING:
            raise GenericError(409, "A denúncia já foi encerrada.", "report_conflict")
        serializer = ResolutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report.status = serializer.validated_data["status"]
        report.resolution = serializer.validated_data["resolution"]
        report.reviewed_by = request.user
        report.reviewed_at = timezone.now()
        report.save()
        return Response(self.get_serializer(report).data)


class SubmissionViewSet(UpdateModelMixin, DestroyModelMixin, ReadOnlyModelViewSet):
    """Submissões do próprio usuário. Permite corrigir pendências, rejeições e pedidos de alteração."""

    queryset = Question.objects.all().order_by("id")
    serializer_class = QuestionSerializer
    permission_classes = [IsAuthenticated, CanConsultQuestions]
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
        if self.action in ("update", "partial_update", "archive"):
            return owned.filter(status__in=Question.AUTHOR_EDITABLE)
        if self.action == "history":
            return owned
        return owned.filter(status=Status.PENDING)

    @extend_schema(responses=QuestionSerializer)
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @extend_schema(responses=QuestionSerializer)
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    @extend_schema(description="Exclui pendências sem histórico. Arquiva as demais pendências.")
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @transaction.atomic
    def perform_destroy(self, instance):
        pending = get_object_or_404(self.get_queryset().select_for_update(), pk=instance.pk)
        if pending.reviews.exists():
            archive_locked(pending, self.request.user)
        else:
            pending.delete()


class MySubmissionsViewSet(SubmissionViewSet):
    """O autor pode corrigir pendências, rejeições e pedidos de alteração."""

    http_method_names = [*SubmissionViewSet.http_method_names, "post"]

    @extend_schema(
        request=None, responses=QuestionSerializer, summary="Arquivar uma submissão própria"
    )
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def archive(self, request, pk=None):
        question = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
        archive_locked(question, request.user)
        return Response(QuestionSerializer(question).data)

    @extend_schema(responses=SubmissionHistorySerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request, pk=None):
        question = self.get_object()
        return Response(SubmissionHistorySerializer(question.reviews.all(), many=True).data)

    @extend_schema(request=None, responses=QuestionSerializer)
    @action(detail=True, methods=["post"])
    def resubmit(self, request, pk=None):
        question = transition(pk=pk, actor=request.user, action=Action.RESUBMIT)
        return Response(QuestionSerializer(question).data)


@pending_questions_schema
class PendingQuestionsViewSet(SubmissionViewSet):
    def get_queryset(self):
        return super().get_queryset().filter(status=Status.PENDING)


@review_questions_schema
class ReviewQuestionsViewSet(UpdateModelMixin, ReadOnlyModelViewSet):
    queryset = Question.objects.order_by("updated_at", "pk")
    serializer_class = ReviewQuestionSerializer
    permission_classes = [IsAdminUser, CanConsultQuestions]
    pagination_class = StandardResultsSetPagination
    http_method_names = ["get", "put", "patch", "post"]

    def get_serializer_class(self):
        if self.action in ("update", "partial_update"):
            return ReviewEditSerializer
        if self.action == "retrieve":
            return ReviewDetailSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        if self.action == "list":
            return self.queryset.filter(status=Status.PENDING).prefetch_related("alternatives")
        if self.action == "retrieve":
            return self.queryset.select_related("submitted_by").prefetch_related(
                "reviews",
                Prefetch(
                    "alternatives__sources", queryset=CorrectAnswersSources.objects.defer("image")
                ),
            )
        if self.action in ("update", "partial_update"):
            return self.queryset.filter(
                Q(status__in=[Status.PENDING, Status.APPROVED]) | IMPORTED_CORRECTIONS
            )
        return self.queryset.all()

    def update(self, request, *args, **kwargs):
        if "status" in request.data:
            raise ValidationError({"status": "Use a ação de revisão correspondente."})
        return super().update(request, *args, **kwargs)

    @extend_schema(
        summary="Listar importações sem autor que precisam de correção",
        responses=ReviewQuestionSerializer(many=True),
    )
    @action(detail=False, methods=["get"], url_path="imported-corrections")
    def imported_corrections(self, request):
        rows = self.queryset.filter(IMPORTED_CORRECTIONS).prefetch_related("alternatives")
        return self.get_paginated_response(
            self.get_serializer(self.paginate_queryset(rows), many=True).data
        )

    @extend_schema(
        request=None, responses=ReviewQuestionSerializer, summary="Reenviar importação sem autor"
    )
    @action(detail=True, methods=["post"])
    def resubmit(self, request, pk=None):
        question = transition(pk=pk, actor=request.user, action=Action.RESUBMIT, imported=True)
        return Response(ReviewQuestionSerializer(question).data)

    def decide(self, request, pk, decision, serializer_class):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = transition(
            pk=pk, actor=request.user, action=decision, **serializer.validated_data
        )
        return Response(ReviewQuestionSerializer(question).data)

    @extend_schema(request=FeedbackSerializer, responses=ReviewQuestionSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.decide(request, pk, Action.APPROVE, FeedbackSerializer)

    @extend_schema(request=RejectionSerializer, responses=ReviewQuestionSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self.decide(request, pk, Action.REJECT, RejectionSerializer)

    @extend_schema(request=FeedbackSerializer, responses=ReviewQuestionSerializer)
    @action(detail=True, methods=["post"], url_path="request-changes")
    def request_changes(self, request, pk=None):
        return self.decide(request, pk, Action.REQUEST_CHANGES, FeedbackSerializer)

    @extend_schema(request=DuplicateSerializer, responses=ReviewQuestionSerializer)
    @action(detail=True, methods=["post"], url_path="mark-duplicate")
    def mark_duplicate(self, request, pk=None):
        return self.decide(request, pk, Action.MARK_DUPLICATE, DuplicateSerializer)

    @extend_schema(responses=ReviewHistorySerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request, pk=None):
        question = self.get_object()
        return Response(ReviewHistorySerializer(question.reviews.all(), many=True).data)


@alternative_schema
class AlternativeViewSet(ModelViewSet):
    permission_classes = [IsAuthenticated, CanEditAlternative, CanConsultQuestions]
    serializer_class = AlternativeSerializer
    http_method_names = ["post", "put", "delete", "patch"]
    queryset = Alternative.objects.exclude(question__status=Status.ARCHIVED)

    @transaction.atomic
    def perform_destroy(self, instance):
        question = get_object_or_404(
            Question.objects.exclude(status=Status.ARCHIVED).select_for_update(),
            pk=instance.question_id,
        )
        instance.question = question
        self.check_object_permissions(self.request, instance)
        question.log_staff_edit(self.request.user, [f"deleted_alternative:{instance.pk}"])
        remove_option(instance)
        check_format(question)
        publish_locked(question)

    @extend_schema(
        request=ExplanationSerializer,
        responses=ExplanationSerializer,
        summary="Publicar justificativa textual ou removê-la com texto vazio",
    )
    @action(detail=True, methods=["put"], permission_classes=[IsAdminUser, CanConsultQuestions])
    @transaction.atomic
    def explanation(self, request, pk=None):
        serializer = ExplanationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(
            self.get_queryset().select_related("question").select_for_update(), pk=pk
        )
        if item.explanation == serializer.validated_data["explanation"] and bool(
            item.explanation
        ) == bool(item.explanation_at):
            return Response(serializer.data)
        item.explanation = serializer.validated_data["explanation"]
        item.explanation_by = request.user if item.explanation else None
        item.explanation_at = timezone.now() if item.explanation else None
        item.save(update_fields=["explanation", "explanation_by", "explanation_at"])
        publish_locked(item.question)
        item.question.log_staff_edit(request.user, [f"explanation:{item.pk}"])
        return Response(serializer.data)


class CorrectAnswersSourcesViewSet(ModelViewSet):
    """Evidências privadas. Estudantes acessam seus envios nas questões próprias que podem editar."""

    serializer_class = EvidenceSerializer
    permission_classes = [IsAuthenticated, CanConsultQuestions]
    http_method_names = ["get", "post", "put", "delete", "patch"]

    def get_queryset(self):
        sources = CorrectAnswersSources.objects.order_by("pk")
        if self.action in {"update", "partial_update", "destroy", "review"}:
            sources = sources.exclude(alternative__question__status=Status.ARCHIVED)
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
                alternative__question__status__in=Question.AUTHOR_EDITABLE,
            )
        if self.action in {"update", "partial_update", "destroy", "review"}:
            return sources.select_for_update()
        return sources

    @extend_schema(parameters=[OpenApiParameter("question_id", int, required=True)])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        evidence = serializer.save()
        evidence.alternative.question.log_staff_edit(
            self.request.user, [f"source_created:{evidence.pk}"]
        )

    def perform_update(self, serializer):
        current = serializer.instance
        data = serializer.validated_data
        if current.source == data["source"] and (
            current.source or bytes(current.image) == data["image"]
        ):
            return
        evidence = serializer.save()
        evidence.alternative.question.log_staff_edit(
            self.request.user, [f"source_updated:{evidence.pk}"]
        )

    def perform_destroy(self, instance):
        instance.alternative.question.log_staff_edit(
            self.request.user, [f"source_deleted:{instance.pk}"]
        )
        instance.delete()

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @extend_schema(request=EvidenceDecisionSerializer, responses=EvidenceSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAdminUser, CanConsultQuestions])
    @transaction.atomic
    def review(self, request, pk=None):
        decision = EvidenceDecisionSerializer(data=request.data)
        decision.is_valid(raise_exception=True)
        evidence = self.get_object()
        if evidence.status == decision.validated_data["status"]:
            return Response(self.get_serializer(evidence).data)
        evidence.status = decision.validated_data["status"]
        evidence.reviewed_by = request.user
        evidence.reviewed_at = timezone.now()
        evidence.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        evidence.alternative.question.log_staff_edit(
            request.user, [f"source:{evidence.pk}:{evidence.status}"]
        )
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
