from django.core.validators import URLValidator
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from PIL import Image
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from utils.enums import SourceStatus, Status

from .models import Alternative, CorrectAnswersSources, Question


@extend_schema_field({"type": "string", "format": "binary"})
class EvidenceImageField(serializers.FileField):
    def to_internal_value(self, data):
        upload = super().to_internal_value(data)
        if upload.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("O limite é de 5 MiB por imagem.")
        try:
            with Image.open(upload, formats=["PNG", "JPEG", "WEBP"]) as image:
                if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
                    raise serializers.ValidationError(
                        "Envie uma imagem estática de até 16 megapixels."
                    )
                image.load()
                mime = Image.MIME[image.format]
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise serializers.ValidationError(
                "Envie uma imagem PNG, JPEG ou WebP válida."
            ) from error
        upload.seek(0)
        return upload.read(), mime


class EvidenceSerializer(serializers.ModelSerializer):
    image = EvidenceImageField(
        write_only=True, required=False, help_text="PNG, JPEG ou WebP estático até 5 MiB e 16 MP."
    )
    source = serializers.URLField(
        required=False, max_length=200, validators=[URLValidator(schemes=["http", "https"])]
    )

    class Meta:
        model = CorrectAnswersSources
        fields = [
            "id",
            "alternative",
            "source",
            "image",
            "image_type",
            "status",
            "submitted_by",
            "reviewed_by",
            "created_at",
            "reviewed_at",
        ]
        read_only_fields = [
            "image_type",
            "status",
            "submitted_by",
            "reviewed_by",
            "created_at",
            "reviewed_at",
        ]

    def validate(self, attrs):
        if (
            self.instance
            and "alternative" in attrs
            and attrs["alternative"] != self.instance.alternative
        ):
            raise serializers.ValidationError("Não é possível transferir uma fonte.")
        if ("source" in attrs) == ("image" in attrs):
            raise serializers.ValidationError("Envie uma URL ou uma imagem por vez.")
        if "image" in attrs:
            attrs["image"], attrs["image_type"] = attrs["image"]
            attrs["source"] = ""
        else:
            attrs.update(image=None, image_type="")
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        author = self.context["request"].user
        alternative = validated_data["alternative"]
        question = get_object_or_404(
            Question.objects.exclude(status=Status.ARCHIVED).select_for_update(),
            pk=alternative.question_id,
        )
        if not author.is_staff and (
            question.submitted_by_id != author.pk or question.status not in question.AUTHOR_EDITABLE
        ):
            raise PermissionDenied()
        get_object_or_404(Alternative, pk=alternative.pk, question=question)
        return super().create(
            {
                **validated_data,
                "submitted_by": author,
                "created_at": timezone.now(),
            }
        )

    def update(self, instance, validated_data):
        validated_data.update(
            submitted_by=self.context["request"].user,
            status=SourceStatus.PENDING,
            reviewed_by=None,
            reviewed_at=None,
        )
        return super().update(instance, validated_data)


class EvidenceDecisionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[SourceStatus.VALIDATED, SourceStatus.REJECTED])


class ExplanationSerializer(serializers.Serializer):
    explanation = serializers.CharField(allow_blank=True)
