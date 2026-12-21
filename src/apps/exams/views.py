from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from .execution import prepare_exam_start
from .generation import exam_availability
from .models import ExamAttempt, ExamConfiguration, ExamQuestion
from .schema import exam_attempt_schema, exam_question_schema
from .serializers import (
    ExamAttemptSerializer,
    ExamAvailabilitySerializer,
    ExamConfigurationSerializer,
    ExamQuestionSerializer,
    ExamSelectionSerializer,
)
from .services import finish_exam_attempt


@exam_attempt_schema
class ExamAttemptViewSet(ModelViewSet):
    queryset = ExamAttempt.objects.none()
    serializer_class = ExamAttemptSerializer
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return ExamAttempt.objects.filter(
            user=self.request.user, configuration_snapshot__isnull=True
        )

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def start_exam(self, request):
        """
        Cria um ExamAttempt quando o usuário inicia a prova
        """
        prepare_exam_start(request.user)
        track = request.data.get("track")
        level = request.data.get("level")

        attempt = ExamAttempt.objects.create(user=request.user, track=track, level=level, grade=0.0)
        serializer = self.get_serializer(attempt)
        return Response(serializer.data)

    @action(detail=True, methods=["patch"])
    def finish_exam(self, request, pk=None):
        attempt = self.get_object()
        if request.data != {}:
            raise ValidationError({"detail": "O encerramento não aceita dados."})
        attempt = finish_exam_attempt(attempt)
        serializer = self.get_serializer(attempt)
        return Response(serializer.data)


@exam_question_schema
class ExamQuestionViewSet(ModelViewSet):
    queryset = ExamQuestion.objects.all()
    serializer_class = ExamQuestionSerializer
    http_method_names = ["get", "post"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return self.queryset.filter(
            exam_attempt__user=self.request.user, exam_attempt__configuration_snapshot__isnull=True
        )

    def get_permissions(self):
        if self.action == "create":
            return [IsAdminUser()]
        return super().get_permissions()


class ExamConfigurationListView(ListAPIView):
    """Lista as configurações ativas de simulados, com os blocos na ordem da prova."""

    queryset = ExamConfiguration.objects.filter(is_active=True).prefetch_related("rules")
    serializer_class = ExamConfigurationSerializer
    pagination_class = None


class ExamAvailabilityView(APIView):
    @extend_schema(
        parameters=[ExamSelectionSerializer], responses={200: ExamAvailabilitySerializer}
    )
    def get(self, request):
        """Verifica se o banco tem questões suficientes para cada bloco."""
        selection = ExamSelectionSerializer(data=request.query_params)
        selection.is_valid(raise_exception=True)
        return Response(exam_availability(**selection.validated_data))
