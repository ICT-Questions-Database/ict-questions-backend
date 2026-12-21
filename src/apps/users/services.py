from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from utils.errors import GenericError

from .models import User
from .tasks import notify_account_review


@transaction.atomic
def review_account(*, user_id, reviewer, approve, expected_status):
    user = get_object_or_404(User.objects.select_for_update(), pk=user_id)
    if not user.email_verified_at:
        raise GenericError(409, "E-mail ainda não confirmado.", "email_not_verified")
    allowed = {User.ApprovalStatus.PENDING}
    if approve:
        allowed.add(User.ApprovalStatus.REJECTED)
    if user.is_active or expected_status not in allowed or user.approval_status != expected_status:
        raise GenericError(409, "O estado do cadastro mudou.", "approval_conflict")

    user.approval_status = User.ApprovalStatus.APPROVED if approve else User.ApprovalStatus.REJECTED
    user.is_active = approve
    user.reviewed_by = reviewer
    user.reviewed_at = timezone.now()
    user.save(
        update_fields=[
            "approval_status",
            "is_active",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )

    def enqueue():
        notify_account_review.delay(user.pk, user.approval_status)

    transaction.on_commit(enqueue, robust=True)
    return user
