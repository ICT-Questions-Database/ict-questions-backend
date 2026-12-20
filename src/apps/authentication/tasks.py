from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.users.models import User
from .verification import eligible_recipients, verification_token


def schedule_verification(user_id):
    def enqueue():
        send_verification_email.delay(user_id)

    transaction.on_commit(enqueue, robust=True)


@shared_task(
    ignore_result=True,
    autoretry_for=(OSError, SMTPException),
    retry_backoff=True,
    max_retries=3,
)
def send_verification_email(user_id):
    user = eligible_recipients().filter(pk=user_id).first()
    if user is None:
        return

    now = timezone.now()
    pending = User.objects.filter(pk=user_id, is_active=False, email_verified_at__isnull=True)
    # Reserve this send across workers without holding a lock during SMTP.
    previous = user.verification_sent_at
    if not pending.filter(email=user.email, verification_sent_at=previous).update(
        verification_sent_at=now
    ):
        return

    try:
        token = verification_token(user, now)
        delivered = send_mail(
            "Confirme seu e-mail no ICT Questions",
            "Copie o código abaixo para confirmar seu e-mail no ICT Questions.\n\n"
            f"{token}\n\n"
            "Após a confirmação, aguarde a aprovação da administração. "
            "Se você não solicitou este cadastro, ignore esta mensagem.",
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
        )
        if not delivered:
            raise SMTPException("Verification email was not sent")
    except Exception:
        pending.filter(verification_sent_at=now).update(verification_sent_at=previous)
        raise
