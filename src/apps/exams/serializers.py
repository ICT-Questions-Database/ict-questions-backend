from rest_framework.exceptions import PermissionDenied
from rest_framework.serializers import CharField, ModelSerializer

from .models import ExamAttempt, ExamConfiguration, ExamQuestion, ExamQuestionRule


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
