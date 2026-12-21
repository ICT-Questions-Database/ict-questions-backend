from rest_framework.serializers import ChoiceField, ModelSerializer, Serializer

from .models import User, UserAnswers


class UserSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class UserRetrieveSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "name",
        ]


class UserPatchSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
        ]
        read_only_fields = ["id", "email"]


class UserAnswersSerializer(ModelSerializer):
    class Meta:
        model = UserAnswers
        fields = "__all__"


class UserReviewSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
            "created_at",
            "email_verified_at",
            "approval_status",
            "is_active",
            "reviewed_at",
            "reviewed_by",
        ]
        read_only_fields = fields


class ApprovalRequestSerializer(Serializer):
    expected_status = ChoiceField(
        choices=[User.ApprovalStatus.PENDING, User.ApprovalStatus.REJECTED],
        default=User.ApprovalStatus.PENDING,
        help_text="Use rejected para aprovar explicitamente um cadastro antes rejeitado.",
    )
