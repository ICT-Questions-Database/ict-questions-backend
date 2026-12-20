from rest_framework.serializers import (
    ModelSerializer,
    Serializer,
    EmailField,
    CharField,
)
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from django.contrib.auth import authenticate

from apps.users.models import User
from utils.validators import validate_account_password, validate_unique_email
from utils.errors import GenericError


class UserRegistrationSerializer(ModelSerializer):
    password = CharField(write_only=True, min_length=8)
    email = EmailField(validators=[validate_unique_email])

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "name",
            "password",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        user = User(email=attrs["email"], name=attrs["name"])
        validate_account_password(attrs["password"], user, "password")
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class UserLoginSerializer(Serializer):
    email = EmailField()
    password = CharField(write_only=True)
    
    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        user = authenticate(username=email, password=password)

        if not user:
            raise GenericError(
                status_code=401,
                detail="Credenciais inválidas.",
                code="invalid_credentials"
            )
        
        if not user.is_active:
            raise GenericError(
                status_code=403,
                detail="Conta inativa ou não verificada.",
                code="account_inactive"
            )
        
        attrs["user"] = user
        return attrs
    

class UserLogoutSerializer(Serializer):
    refresh_token = CharField(required=True)

    def validate_refresh_token(self, value):
        try:
            self.token = RefreshToken(value)
        except TokenError:
            raise GenericError(
                status_code=400,
                detail="Token inválido.",
                code="invalid_token"
            )

        return value

    def validate(self, attrs):
        request = self.context.get("request")
        token_user_id = self.token.payload.get("user_id")

        if request is None or str(token_user_id) != str(request.user.id):
            raise GenericError(
                status_code=403,
                detail="Token não pertence ao usuário autenticado.",
                code="token_owner_mismatch"
            )

        return attrs

    def save(self, **kwargs):
        self.token.blacklist()


class VerifyEmailSerializer(Serializer):
    token = CharField(max_length=1024, write_only=True)


class ResendVerificationSerializer(Serializer):
    email = EmailField(max_length=254)


class ForgotPasswordSerializer(Serializer):
    email = EmailField(max_length=254)


class ResetPasswordSerializer(ForgotPasswordSerializer):
    token = CharField(max_length=128, write_only=True)
    new_password = CharField(max_length=256, write_only=True)
