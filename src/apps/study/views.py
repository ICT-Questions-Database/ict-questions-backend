from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveAPIView
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.questions.permissions import CanConsultQuestions
from utils.pagination import StandardResultsSetPagination
from .models import StudyAttempt
from .serializers import StudyAnswerSerializer, StudyAttemptSerializer
from .services import record_attempt


class StudyAnswerView(CreateAPIView):
    parser_classes = [JSONParser]
    permission_classes = [IsAuthenticated, CanConsultQuestions]
    serializer_class = StudyAnswerSerializer

    @extend_schema(
        summary="Confirmar uma resposta de estudo e registrar a correção",
        responses={
            201: StudyAttemptSerializer,
            400: OpenApiResponse(description="Seleção inválida."),
            403: OpenApiResponse(description="Simulado em andamento."),
            404: OpenApiResponse(description="Questão indisponível para estudo."),
        },
    )
    def post(self, request, pk):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        attempt = record_attempt(user=request.user, question_id=pk, **serializer.validated_data)
        return Response(StudyAttemptSerializer(attempt).data, status=201)


class AttemptHistoryMixin:
    permission_classes = [IsAuthenticated, CanConsultQuestions]
    serializer_class = StudyAttemptSerializer
    queryset = StudyAttempt.objects.none()

    def get_queryset(self):
        return StudyAttempt.objects.filter(user=self.request.user).select_related("question_version")


class StudyAttemptList(AttemptHistoryMixin, ListAPIView):
    """Tentativas do próprio estudante, da mais recente à mais antiga."""

    pagination_class = StandardResultsSetPagination


class StudyAttemptDetail(AttemptHistoryMixin, RetrieveAPIView):
    """Conteúdo e correção preservados no momento da confirmação."""
