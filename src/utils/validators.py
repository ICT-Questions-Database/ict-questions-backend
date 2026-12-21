from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.users.models import User


def validate_unique_email(value: str) -> str:
    if User.objects.filter(email=value).exists():
        raise ValidationError(detail="Email inválido.", code="invalid")
    return value


def validate_account_password(password, user, field):
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise ValidationError({field: exc.messages}) from exc
