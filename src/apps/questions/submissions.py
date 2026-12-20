from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema_field
from rest_framework import serializers

from .evidence import EvidenceSerializer
from .models import Alternative, CorrectAnswersSources, Question
from .serializers import QuestionSerializer
from .validation import validate_alternatives


class SubmissionSourceSerializer(EvidenceSerializer):
    class Meta(EvidenceSerializer.Meta):
        fields = ["source", "image"]
        read_only_fields = []


class SubmissionOptionSerializer(serializers.Serializer):
    text = serializers.CharField()
    is_correct = serializers.BooleanField(default=False)
    sources = SubmissionSourceSerializer(many=True, required=False)


@extend_schema_field(OpenApiTypes.BINARY)
class SubmissionFileField(serializers.FileField):
    """File validated by EvidenceImageField after resolving its index."""


@extend_schema_field(OpenApiTypes.STR)
class SubmissionPayloadField(serializers.JSONField):
    """Multipart sends the JSON object as a text field."""


class MultipartSubmissionSerializer(serializers.Serializer):
    payload = SubmissionPayloadField(help_text="Objeto da submissão serializado em JSON.")
    images = serializers.ListField(
        child=SubmissionFileField(), required=False,
        help_text="Arquivos em ordem de referência, a partir do índice zero.",
    )

    def validate(self, attrs):
        payload = attrs["payload"]
        if not isinstance(payload, dict) or not isinstance(payload.get("alternatives"), list):
            raise serializers.ValidationError({"payload": "Envie a questão com as alternativas."})

        files = dict(enumerate(attrs.get("images", [])))
        for option in payload["alternatives"]:
            if not isinstance(option, dict) or not isinstance(option.get("sources", []), list):
                raise serializers.ValidationError({"payload": "Alternativa ou fontes inválidas."})
            for source in option.get("sources", []):
                if not isinstance(source, dict) or "image" not in source:
                    continue
                index = source["image"]
                if type(index) is not int or index not in files:
                    raise serializers.ValidationError({"images": "Índice de imagem inválido ou repetido."})
                source["image"] = files.pop(index)
        if files:
            raise serializers.ValidationError({"images": "Há imagens sem alternativa vinculada."})
        return attrs


class QuestionSubmissionSerializer(QuestionSerializer):
    alternatives = SubmissionOptionSerializer(many=True, required=False, max_length=4)

    def to_internal_value(self, data):
        if hasattr(data, "getlist"):
            if "payload" in data:
                if set(data) - {"payload", "images"} or len(data.getlist("payload")) != 1:
                    raise serializers.ValidationError({"payload": "Envie apenas um payload e o campo images."})
                envelope = MultipartSubmissionSerializer(data=data)
                envelope.is_valid(raise_exception=True)
                data = envelope.validated_data["payload"]
            elif self.context["request"].FILES or "alternatives" in data:
                raise serializers.ValidationError({"payload": "Use o campo payload para o envio integrado."})
        return super().to_internal_value(data)

    def validate(self, attrs):
        if "alternatives" not in attrs:
            return attrs  # Legacy clients create a pending question before its options.
        items = [
            Alternative(text=option["text"], is_correct=option["is_correct"])
            for option in attrs["alternatives"]
        ]
        try:
            validate_alternatives(attrs["question_type"], attrs["has_answer_key"], items)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"alternatives": exc.messages}) from exc
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        options = validated_data.pop("alternatives", None)
        if options is None:
            return super().create(validated_data)

        question = Question.objects.create(**validated_data)
        for position, option in enumerate(options, start=1):
            item = Alternative.objects.create(
                question=question, position=position, text=option["text"], is_correct=option["is_correct"]
            )
            for source in option.get("sources", []):
                CorrectAnswersSources.objects.create(
                    alternative=item, submitted_by=question.submitted_by,
                    created_at=timezone.now(), **source,
                )
        return question

    def to_representation(self, instance):
        return QuestionSerializer(instance, context=self.context).data


class OptionEditSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    text = serializers.CharField(required=False)
    is_correct = serializers.BooleanField(required=False)

    def to_internal_value(self, data):
        if isinstance(data, dict) and "sources" in data:
            raise serializers.ValidationError({"sources": "Edite as fontes na rota correct-answers-source/."})
        return super().to_internal_value(data)

    def validate(self, attrs):
        if "id" not in attrs or not ({"text", "is_correct"} & attrs.keys()):
            raise serializers.ValidationError("Informe o id e o texto ou a marcação da alternativa.")
        return attrs


class SubmissionEditSerializer(QuestionSerializer):
    alternatives = OptionEditSerializer(many=True, required=False, allow_empty=False, max_length=4)

    def update_locked(self, question, validated_data):
        edits = validated_data.pop("alternatives", [])
        if not edits:
            return super().update_locked(question, validated_data)

        options = {item.pk: item for item in question.alternatives.select_for_update()}
        for edit in edits:
            item = options.pop(edit["id"], None)
            if item is None:
                raise serializers.ValidationError({"alternatives": "ID inválido ou repetido."})
            changes = {
                key: edit[key] for key in ("text", "is_correct")
                if key in edit and getattr(item, key) != edit[key]
            }
            if changes:
                Alternative.objects.filter(pk=item.pk).update(
                    **changes, explanation="", explanation_by=None, explanation_at=None,
                )

        return super().update_locked(question, validated_data, complete=True)

    def to_representation(self, instance):
        return QuestionSerializer(instance, context=self.context).data
