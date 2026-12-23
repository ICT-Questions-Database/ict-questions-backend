from rest_framework import serializers

from apps.study.serializers import PositiveIntegerField
from utils.enums import QuestionType

from .models import ExamAttempt, ExamQuestion
from .serializers import ExamSelectionSerializer


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and data.keys() - self.fields.keys():
            raise serializers.ValidationError({"non_field_errors": ["Campos não permitidos."]})
        return super().to_internal_value(data)


class StartInput(StrictInput, ExamSelectionSerializer):
    pass


class AnswerInput(StrictInput):
    selected_alternatives = serializers.ListField(
        child=PositiveIntegerField(min_value=1), max_length=4
    )


class FlagInput(StrictInput):
    flagged = serializers.BooleanField()

    def to_internal_value(self, data):
        if isinstance(data, dict) and type(data.get("flagged")) is not bool:
            raise serializers.ValidationError({"flagged": ["Envie true ou false."]})
        return super().to_internal_value(data)


class ActiveExamSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExamAttempt
        fields = ["id", "track", "level", "start_date", "deadline"]


class OptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    text = serializers.CharField()


class ExamItemSerializer(serializers.ModelSerializer):
    text = serializers.CharField()
    question_type = serializers.ChoiceField(choices=QuestionType.choices)
    alternatives = OptionSerializer(many=True)
    selected_alternatives = serializers.ListField(child=serializers.IntegerField())

    class Meta:
        model = ExamQuestion
        fields = [
            "id",
            "position",
            "question_type",
            "text",
            "alternatives",
            "selected_alternatives",
            "flagged",
        ]

    def item_data(self, instance):
        content = instance.question_version.content
        options = {option["id"]: option for option in content["alternatives"]}
        return {
            "id": instance.pk,
            "position": instance.position,
            "text": content["text"],
            "question_type": content["question_type"],
            "alternatives": [options[pk] for pk in instance.alternative_order],
            "selected_alternatives": instance.selected_alternatives,
            "flagged": instance.flagged,
        }

    def to_representation(self, instance):
        return super().to_representation(self.item_data(instance))
