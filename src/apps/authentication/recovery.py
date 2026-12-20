from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.users.models import User
from utils.errors import GenericError


class RecoveryTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        # Bind the Django token to one delivery, even for same-second resends.
        return f"{super()._make_hash_value(user, timestamp)}:{user.password_reset_sent_at}"


recovery_tokens = RecoveryTokenGenerator()


def recovery_accounts():
    return User.objects.filter(is_active=True, approval_status=User.ApprovalStatus.APPROVED)


@transaction.atomic
def reset_password(*, email, token, new_password):
    user = recovery_accounts().select_for_update().filter(email=email).first()
    if (
        not user
        or not user.password_reset_sent_at
        or not user.has_usable_password()
        or not recovery_tokens.check_token(user, token)
    ):
        raise GenericError(400, "Código inválido ou expirado.", "invalid_reset_token")

    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"new_password": exc.messages}) from exc

    user.set_password(new_password)
    user.password_reset_sent_at = None
    user.session_version += 1
    user.save(update_fields=["password", "password_reset_sent_at", "session_version", "updated_at"])
