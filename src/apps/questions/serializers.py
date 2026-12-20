from apps.questions.models import Question, Alternative, CorrectAnswersSources
from rest_framework.exceptions import PermissionDenied
from rest_framework.serializers import ModelSerializer
from utils.enums import Status


class AlternativeSerializer(ModelSerializer):
    def validate_question(self, question):
        user = self.context["request"].user
        if not user.is_staff and (
            question.submitted_by_id != user.pk or question.status != Status.PENDING
        ):
            raise PermissionDenied()
        return question

    class Meta:
        model = Alternative
        fields = [
            "id",
            "question",
            "text",
            "is_correct"
        ]


class QuestionSerializer(ModelSerializer):
    alternatives = AlternativeSerializer(many=True, read_only=True)

    class Meta:
        model = Question
        fields = [
            "id",
            "text",
            "level",
            "has_answer",
            "has_multiple_answers",
            "track",
            "weight",
            "status",
            "reviewed_at",
            "alternatives"
        ]
        read_only_fields = ["status", "reviewed_at", "alternatives"]


class ReviewQuestionSerializer(QuestionSerializer):
    class Meta(QuestionSerializer.Meta):
        fields = QuestionSerializer.Meta.fields + ["submitted_by", "reviewed_by"]
        read_only_fields = QuestionSerializer.Meta.read_only_fields + [
            "submitted_by", "reviewed_by"
        ]


class CorrectAnswersSourcesSerializer(ModelSerializer):
    class Meta:
        model = CorrectAnswersSources
        fields = [
            "id",
            "alternative",
            "source"
        ]
