from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.questions.grading import Outcome
from apps.questions.permissions import CanConsultQuestions
from utils.enums import QuestionType
from utils.errors import GenericError

from .closure import close_owned, items_for, outcome_for, score_exam
from .execution_serializers import ExamItemSerializer
from .models import ExamAttempt


class HistorySerializer(serializers.ModelSerializer):
    score = serializers.DecimalField(
        max_digits=6, decimal_places=2, source="result.score", allow_null=True
    )
    passed = serializers.BooleanField(source="result.passed", allow_null=True)

    class Meta:
        model = ExamAttempt
        fields = [
            "id",
            "track",
            "level",
            "start_date",
            "end_date",
            "duration",
            "closure",
            "score",
            "passed",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.result is None and instance.closure == ExamAttempt.Closure.EXPIRED:
            # Expirations from before the result snapshot migration.
            score = Decimal(str(instance.grade))
            data["score"] = format(score, ".2f")
            data["passed"] = score >= Decimal(instance.configuration_snapshot["passing_score"])
        return data


class PerformanceSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    correct = serializers.IntegerField()
    unanswered = serializers.IntegerField()
    score = serializers.DecimalField(max_digits=6, decimal_places=2)
    possible = serializers.DecimalField(max_digits=6, decimal_places=2)


class BlockSerializer(PerformanceSerializer):
    question_type = serializers.ChoiceField(choices=QuestionType.choices)


class ResultSerializer(PerformanceSerializer):
    passed = serializers.BooleanField()
    blocks = BlockSerializer(many=True)


class ExamResultsSerializer(serializers.ModelSerializer):
    result = ResultSerializer()

    class Meta:
        model = ExamAttempt
        fields = ["id", "track", "level", "start_date", "end_date", "duration", "closure", "result"]


class ReviewedOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    text = serializers.CharField()
    is_correct = serializers.BooleanField()
    explanation = serializers.CharField(allow_blank=True)


class ReviewedItemSerializer(ExamItemSerializer):
    alternatives = ReviewedOptionSerializer(many=True)
    outcome = serializers.ChoiceField(choices=[state.value for state in Outcome])
    earned = serializers.DecimalField(max_digits=6, decimal_places=2)

    class Meta(ExamItemSerializer.Meta):
        fields = [*ExamItemSerializer.Meta.fields, "outcome", "earned", "points"]

    def item_data(self, instance):
        outcome = outcome_for(instance)
        return {
            **super().item_data(instance),
            "points": instance.points,
            "outcome": outcome.value,
            "earned": outcome.points(instance.points),
        }


def scored_exam(user, exam_id):
    attempt = close_owned(user, exam_id)
    if attempt.closure == ExamAttempt.Closure.ABANDONED:
        raise GenericError(
            403, "Simulados abandonados não têm resultado ou revisão.", "abandoned_exam"
        )
    if attempt.end_date is None:
        raise GenericError(409, "O simulado ainda está em andamento.", "active_exam")
    return attempt


class ExamResults(APIView):
    @extend_schema(responses=ExamResultsSerializer)
    def get(self, request, exam_id):
        attempt = scored_exam(request.user, exam_id)
        if attempt.result is None:
            attempt.result = score_exam(attempt)
        return Response(ExamResultsSerializer(attempt).data)


class ExamReview(APIView):
    permission_classes = [IsAuthenticated, CanConsultQuestions]

    @extend_schema(responses=ReviewedItemSerializer(many=True))
    def get(self, request, exam_id):
        attempt = scored_exam(request.user, exam_id)
        return Response(ReviewedItemSerializer(items_for(attempt), many=True).data)


class ExamReviewDetail(APIView):
    permission_classes = [IsAuthenticated, CanConsultQuestions]

    @extend_schema(responses=ReviewedItemSerializer)
    def get(self, request, exam_id, item_id):
        attempt = scored_exam(request.user, exam_id)
        item = get_object_or_404(items_for(attempt), pk=item_id)
        return Response(ReviewedItemSerializer(item).data)
