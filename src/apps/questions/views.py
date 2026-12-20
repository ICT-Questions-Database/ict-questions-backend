from apps.questions.serializers import (
    check_format,
    QuestionSerializer,
    ReviewQuestionSerializer,
    AlternativeSerializer,
    CorrectAnswersSourcesSerializer,
)
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.db.models import Q
from django_filters.rest_framework import DjangoFilterBackend
from .models import Question, Alternative, CorrectAnswersSources
from .permissions import CanEditAlternative, IsAdminOrReadOnly
from .filters import QuestionFilter
from .schema import (
    question_schema,
    pending_questions_schema,
    review_questions_schema,
    alternative_schema,
    correct_answers_sources_schema,
)
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from utils.pagination import StandardResultsSetPagination
from utils.enums import Status


@question_schema
class QuestionViewSet(ModelViewSet):
    queryset = Question.objects.filter(status=Status.APPROVED).order_by("id")
    serializer_class = QuestionSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = QuestionFilter
    http_method_names = ["get", "post"]

    def perform_create(self, serializer):
        serializer.save(submitted_by=self.request.user, status=Status.PENDING)


@pending_questions_schema
class PendingQuestionsViewSet(ModelViewSet):
    queryset = Question.objects.all().order_by("id")
    serializer_class = QuestionSerializer
    pagination_class = StandardResultsSetPagination
    http_method_names = ["get", "put", "patch", "delete"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return self.queryset.filter(submitted_by=self.request.user, status=Status.PENDING)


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


@correct_answers_sources_schema
class CorrectAnswersSourcesViewSet(ModelViewSet):
    serializer_class = CorrectAnswersSourcesSerializer
    http_method_names = ["get", "post", "put", "delete", "patch"]

    permission_classes = [IsAdminOrReadOnly]

    def get_queryset(self):
        question_id = self.request.query_params.get("question_id")
        if not question_id or not question_id.isdecimal():
            return CorrectAnswersSources.objects.none()

        sources = CorrectAnswersSources.objects.filter(alternative__question_id=question_id)
        if self.request.user.is_staff:
            return sources
        return sources.filter(
            Q(alternative__question__status=Status.APPROVED)
            | Q(
                alternative__question__submitted_by=self.request.user,
                alternative__question__status=Status.PENDING,
            )
        )
