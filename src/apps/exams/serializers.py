from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.serializers import CharField, ModelSerializer

from utils.enums import QuestionType, Track

from .models import (
    EXAM_LEVEL_CHOICES,
    ExamAttempt,
    ExamConfiguration,
    ExamQuestion,
    ExamQuestionRule,
)


class ExamAttemptSerializer(ModelSerializer):
    track_display = CharField(source="get_track_display", read_only=True)
    level_display = CharField(source="get_level_display", read_only=True)

    class Meta:
        model = ExamAttempt
        fields = [
            "id",
            "user",
            "grade",
            "track",
            "track_display",
            "level",
            "level_display",
            "start_date",
            "end_date",
            "duration",
        ]
        read_only_fields = ["start_date", "end_date", "duration", "track_display", "level_display"]


class ExamQuestionSerializer(ModelSerializer):
    def validate_exam_attempt(self, attempt):
        if (
            attempt.configuration_snapshot is not None
            or attempt.user_id != self.context["request"].user.pk
        ):
            raise PermissionDenied()
        return attempt

    class Meta:
        model = ExamQuestion
        fields = ["id", "exam_attempt", "question"]


class ExamQuestionRuleSerializer(ModelSerializer):
    class Meta:
        model = ExamQuestionRule
        fields = ["question_type", "quantity", "points"]


class ExamConfigurationSerializer(ModelSerializer):
    rules = ExamQuestionRuleSerializer(many=True, read_only=True)

    class Meta:
        model = ExamConfiguration
        fields = ["track", "level", "version", "duration_minutes", "passing_score", "rules"]


class ExamSelectionSerializer(serializers.Serializer):
    track = serializers.ChoiceField(choices=Track.choices)
    level = serializers.ChoiceField(choices=EXAM_LEVEL_CHOICES)


class BlockAvailabilitySerializer(serializers.Serializer):
    question_type = serializers.ChoiceField(choices=QuestionType.choices)
    required = serializers.IntegerField()
    available = serializers.IntegerField()
    missing = serializers.IntegerField()


class ExamAvailabilitySerializer(serializers.Serializer):
    can_start = serializers.BooleanField()
    blocks = BlockAvailabilitySerializer(many=True)
