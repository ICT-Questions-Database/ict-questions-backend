from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .closure import close_owned
from .models import ExamAttempt


class ClosedExamSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamAttempt
        fields = ["id", "closure", "end_date", "duration"]


class FinishExam(APIView):
    action = ExamAttempt.Closure.FINISHED

    @extend_schema(request=None, responses=ClosedExamSerializer)
    def post(self, request, exam_id):
        if request.data != {}:
            raise serializers.ValidationError({"detail": "Envie a requisição sem dados."})
        attempt = close_owned(request.user, exam_id, self.action)
        return Response(ClosedExamSerializer(attempt).data)


class AbandonExam(FinishExam):
    action = ExamAttempt.Closure.ABANDONED
