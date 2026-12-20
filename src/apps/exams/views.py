from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAdminUser
from .models import ExamAttempt, ExamQuestion
from .serializers import ExamAttemptSerializer, ExamQuestionSerializer
from .services import finish_exam_attempt
from .schema import exam_attempt_schema, exam_question_schema


@exam_attempt_schema
class ExamAttemptViewSet(ModelViewSet):
    queryset = ExamAttempt.objects.none()
    serializer_class = ExamAttemptSerializer
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return ExamAttempt.objects.filter(user=self.request.user)

    @action(detail=False, methods=["post"])
    def start_exam(self, request):
        """
        Cria um ExamAttempt quando o usuário inicia a prova
        """
        track = request.data.get("track")
        level = request.data.get("level")

        attempt = ExamAttempt.objects.create(
            user=request.user, track=track, level=level, grade=0.0
        )
        serializer = self.get_serializer(attempt)
        return Response(serializer.data)

    @action(detail=True, methods=["patch"])
    def finish_exam(self, request, pk=None):
        attempt = self.get_object()
        grade = request.data.get("grade")

        attempt = finish_exam_attempt(attempt, grade)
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
        return self.queryset.filter(exam_attempt__user=self.request.user)

    def get_permissions(self):
        if self.action == "create":
            return [IsAdminUser()]
        return super().get_permissions()
