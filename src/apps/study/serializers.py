from rest_framework import serializers

from utils.enums import Level, QuestionType, Track

from .models import StudyAttempt


class PositiveIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            self.fail("invalid")
        return super().to_internal_value(data)


class StudyAnswerSerializer(serializers.Serializer):
    version = PositiveIntegerField(min_value=1)
    selected_alternatives = serializers.ListField(
        child=PositiveIntegerField(min_value=1),
        allow_empty=False,
        max_length=4,
    )


class SnapshotAlternativeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    text = serializers.CharField()
    is_correct = serializers.BooleanField()
    explanation = serializers.CharField(allow_blank=True)


class QuestionSnapshotSerializer(serializers.Serializer):
    text = serializers.CharField()
    track = serializers.ChoiceField(choices=Track.choices)
    level = serializers.ChoiceField(choices=Level.choices)
    question_type = serializers.ChoiceField(choices=QuestionType.choices)
    alternatives = SnapshotAlternativeSerializer(many=True)


class StudyAttemptSerializer(serializers.ModelSerializer):
    selected_alternatives = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    snapshot = QuestionSnapshotSerializer(read_only=True)

    class Meta:
        model = StudyAttempt
        fields = [
            "id",
            "question",
            "answered_at",
            "is_correct",
            "selected_alternatives",
            "snapshot",
        ]
        read_only_fields = fields


class StudyOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    text = serializers.CharField()


class StudyQuestionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    version = serializers.IntegerField()
    text = serializers.CharField()
    track = serializers.ChoiceField(choices=Track.choices)
    level = serializers.ChoiceField(choices=Level.choices)
    question_type = serializers.ChoiceField(choices=QuestionType.choices)
    alternatives = StudyOptionSerializer(many=True)

    def to_representation(self, instance):
        version = instance.current_version
        return super().to_representation(
            {
                **version.content,
                "id": instance.pk,
                "version": version.version,
            }
        )
