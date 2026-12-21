from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db.models import Q
from django.utils import timezone

from apps.users.models import User

TOKEN_SALT = "authentication.verify-email"


def eligible_recipients():
    cutoff = timezone.now() - timedelta(seconds=settings.EMAIL_VERIFICATION_COOLDOWN_SECONDS)
    return User.objects.filter(
        Q(verification_sent_at__isnull=True) | Q(verification_sent_at__lte=cutoff),
        is_active=False,
        approval_status=User.ApprovalStatus.PENDING,
        email_verified_at__isnull=True,
    )


def verification_token(user, sent_at):
    return signing.dumps(
        [user.pk, user.email, sent_at.isoformat()],
        salt=TOKEN_SALT,
    )


def confirm_email(token):
    try:
        user_id, email, sent_at = signing.loads(
            token, salt=TOKEN_SALT, max_age=settings.EMAIL_VERIFICATION_TTL_SECONDS
        )
    except signing.BadSignature:
        return False

    # Consume the latest token exactly once, even for simultaneous requests.
    return (
        User.objects.filter(
            pk=user_id,
            email=email,
            verification_sent_at=sent_at,
            email_verified_at__isnull=True,
            is_active=False,
            approval_status=User.ApprovalStatus.PENDING,
        ).update(email_verified_at=timezone.now())
        == 1
    )
