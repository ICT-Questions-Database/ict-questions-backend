from rest_framework import serializers

from .models import QuestionReport

ReportState = QuestionReport.State


class ReportSubmissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuestionReport
        fields = ("id", "question", "description", "status", "created_at")
        read_only_fields = ("id", "question", "status", "created_at")


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuestionReport
        fields = (
            "id",
            "question",
            "reported_by",
            "description",
            "status",
            "created_at",
            "reviewed_by",
            "resolution",
            "reviewed_at",
        )
        read_only_fields = fields


class ResolutionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            ReportState.RESOLVED,
            ReportState.DISMISSED,
        ]
    )
    resolution = serializers.CharField()
