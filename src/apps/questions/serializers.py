from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.serializers import ModelSerializer

from utils.enums import QuestionType, Status

from .models import Alternative, Question
from .validation import validate_alternatives
from .versions import publish_locked, published_content


def check_format(question, *, complete=False):
    try:
        validate_alternatives(
            question.question_type,
            question.has_answer_key,
            list(question.alternatives.all()),
            complete=complete or question.status == Status.APPROVED,
        )
    except DjangoValidationError as error:
        raise serializers.ValidationError({"alternatives": error.messages}) from error


def cleared_explanation():
    return {"explanation": "", "explanation_by": None, "explanation_at": None}


def update_option(item, data):
    changes = {
        key: data[key]
        for key in ("text", "is_correct")
        if key in data and data[key] != getattr(item, key)
    }
    if not changes:
        return False
    changes.update(cleared_explanation())
    for field, value in changes.items():
        setattr(item, field, value)
    item.save(update_fields=list(changes))
    return True


def remove_option(item):
    if item.useranswers_set.exists():
        raise serializers.ValidationError(
            {"alternatives": "Alternativa usada em resposta anterior."}
        )
    item.delete()


class AlternativeSerializer(ModelSerializer):
    def validate_question(self, question):
        user = self.context["request"].user
        if question.status == Status.ARCHIVED:
            raise PermissionDenied()
        if not user.is_staff and (
            question.submitted_by_id != user.pk or question.status not in question.AUTHOR_EDITABLE
        ):
            raise PermissionDenied()
        if self.instance and self.instance.question_id != question.pk:
            raise serializers.ValidationError(
                "Não é possível transferir alternativas entre questões."
            )
        return question

    @transaction.atomic
    def create(self, validated_data):
        question = get_object_or_404(
            Question.objects.select_for_update(), pk=validated_data["question"].pk
        )
        self.validate_question(question)
        used = set(question.alternatives.values_list("position", flat=True))
        position = next(i for i in range(1, len(used) + 2) if i not in used)
        item = super().create({**validated_data, "position": position})
        check_format(question)
        publish_locked(question)
        question.log_staff_edit(self.context["request"].user, [f"alternative:{item.pk}"])
        return item

    @transaction.atomic
    def update(self, instance, validated_data):
        question = get_object_or_404(Question.objects.select_for_update(), pk=instance.question_id)
        self.validate_question(question)
        instance = get_object_or_404(Alternative, pk=instance.pk, question=question)
        if update_option(instance, validated_data):
            check_format(question)
            publish_locked(question)
            question.log_staff_edit(self.context["request"].user, [f"alternative:{instance.pk}"])
        return instance

    class Meta:
        model = Alternative
        fields = [
            "id",
            "question",
            "text",
            "is_correct",
            "position",
            "explanation",
        ]
        read_only_fields = ["position", "explanation"]
        # DRF would check the default position before create() assigns a free slot.
        validators = []


class QuestionSerializer(ModelSerializer):
    alternatives = AlternativeSerializer(many=True, read_only=True)
    weight = serializers.DecimalField(
        max_digits=6, decimal_places=2, min_value=Decimal("0.01"), required=False
    )
    has_answer = serializers.BooleanField(source="has_answer_key", read_only=True)
    has_multiple_answers = serializers.SerializerMethodField()

    def get_has_multiple_answers(self, obj) -> bool:
        return obj.question_type == QuestionType.MULTIPLE_ANSWER

    def to_internal_value(self, data):
        # Accept legacy request bodies while clients migrate to explicit types.
        if isinstance(data, dict):
            data = data.copy()
            if "has_answer" in data and "has_answer_key" not in data:
                data["has_answer_key"] = data["has_answer"]
            if "has_multiple_answers" in data and "question_type" not in data:
                try:
                    multiple = serializers.BooleanField().run_validation(
                        data["has_multiple_answers"]
                    )
                except serializers.ValidationError as error:
                    raise serializers.ValidationError(
                        {"has_multiple_answers": error.detail}
                    ) from error
                if multiple:
                    data["question_type"] = QuestionType.MULTIPLE_ANSWER
                elif self.instance and self.instance.question_type == QuestionType.TRUE_FALSE:
                    data["question_type"] = QuestionType.TRUE_FALSE
                else:
                    data["question_type"] = QuestionType.SINGLE_ANSWER
        return super().to_internal_value(data)

    @transaction.atomic
    def create(self, validated_data):
        question = super().create(validated_data)
        if question.question_type == QuestionType.TRUE_FALSE:
            Alternative.objects.bulk_create(
                [
                    Alternative(question=question, position=i, text=text, is_correct=False)
                    for i, text in enumerate(("True", "False"), 1)
                ]
            )
        return question

    @transaction.atomic
    def update(self, instance, validated_data):
        question = get_object_or_404(
            self.context["view"].get_queryset().select_for_update(), pk=instance.pk
        )
        changed_options = self.edit_options(question, validated_data)
        fields = [key for key, value in validated_data.items() if getattr(question, key) != value]
        if {"text", "question_type", "has_answer_key"}.intersection(fields):
            question.alternatives.update(**cleared_explanation())
        if changed_options:
            fields.append("alternatives")
        if fields:
            question = super().update(question, validated_data)
            check_format(question, complete=changed_options)
            publish_locked(question)
            question.log_staff_edit(self.context["request"].user, fields)
        return question

    def edit_options(self, question, validated_data):
        return False

    class Meta:
        model = Question
        fields = [
            "id",
            "text",
            "level",
            "question_type",
            "has_answer_key",
            "has_answer",
            "has_multiple_answers",
            "track",
            "weight",
            "status",
            "reviewed_at",
            "alternatives",
        ]
        read_only_fields = ["status", "reviewed_at", "alternatives"]


class ReviewQuestionSerializer(QuestionSerializer):
    class Meta(QuestionSerializer.Meta):
        fields = QuestionSerializer.Meta.fields + ["submitted_by", "reviewed_by"]
        read_only_fields = QuestionSerializer.Meta.read_only_fields + [
            "submitted_by",
            "reviewed_by",
        ]


class ConsultationAlternativeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    question = serializers.IntegerField()
    text = serializers.CharField()
    position = serializers.IntegerField()
    is_correct = serializers.BooleanField(allow_null=True)
    explanation = serializers.CharField(allow_blank=True)


class ConsultationSerializer(QuestionSerializer):
    alternatives = ConsultationAlternativeSerializer(many=True, read_only=True)
    has_multiple_answers = serializers.BooleanField(read_only=True)

    class Meta(QuestionSerializer.Meta):
        fields = [field for field in QuestionSerializer.Meta.fields if field != "reviewed_at"]

    def to_representation(self, instance):
        version = instance.current_version
        # Legacy approved records may predate publication.
        content = (
            version.content if version else published_content(instance, instance.alternatives.all())
        )
        return super().to_representation(
            {
                **content,
                "id": instance.pk,
                "weight": instance.weight,
                "status": instance.status,
                "has_answer_key": instance.has_answer_key,
                "has_multiple_answers": content["question_type"] == QuestionType.MULTIPLE_ANSWER,
                "alternatives": [
                    {
                        **item,
                        "question": instance.pk,
                        "is_correct": item["is_correct"] if instance.has_answer_key else None,
                    }
                    for item in content["alternatives"]
                ],
            }
        )


class ConsultationMetadataSerializer(serializers.Serializer):
    tracks = serializers.ListField(child=serializers.CharField())
    levels = serializers.ListField(child=serializers.CharField())
    question_types = serializers.ListField(child=serializers.CharField())
