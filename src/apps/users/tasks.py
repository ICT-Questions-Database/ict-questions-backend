from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from .models import User


@shared_task(
    ignore_result=True,
    autoretry_for=(OSError, SMTPException),
    retry_backoff=True,
    max_retries=3,
)
def notify_account_review(user_id, decision):
    messages = {
        User.ApprovalStatus.APPROVED: "Seu cadastro foi aprovado. Você já pode acessar o ICT Questions.",
        User.ApprovalStatus.REJECTED: "Seu cadastro no ICT Questions foi rejeitado pela administração.",
    }
    # An administrator may have reversed a rejection before the worker runs.
    email = (
        User.objects.filter(
            pk=user_id,
            approval_status=decision,
            is_active=decision == User.ApprovalStatus.APPROVED,
            reviewed_at__isnull=False,
        )
        .values_list("email", flat=True)
        .first()
    )
    if not email or decision not in messages:
        return
    if not send_mail(
        "Resultado do cadastro no ICT Questions",
        messages[decision],
        settings.DEFAULT_FROM_EMAIL,
        [email],
    ):
        raise SMTPException("Account review notification was not sent")
