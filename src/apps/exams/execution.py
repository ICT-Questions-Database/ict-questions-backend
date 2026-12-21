from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as InvalidSelection
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.questions.grading import AnswerKey
from utils.errors import GenericError

from .models import ExamAttempt, ExamQuestion


def open_attempts(user):
    return ExamAttempt.objects.filter(
        user=user, configuration_snapshot__isnull=False, end_date__isnull=True
    )


def require_time(attempt):
    if attempt.deadline is None or timezone.now() >= attempt.deadline:
        raise GenericError(409, "O prazo do simulado terminou.", "exam_expired")


def items_for(attempt):
    return (
        ExamQuestion.objects.filter(exam_attempt=attempt)
        .select_related("question_version")
        .order_by("position")
    )


@transaction.atomic
def update_item(*, user, exam_id, item_id, selected_alternatives=None, flagged=None):
    attempt = get_object_or_404(open_attempts(user).select_for_update(), pk=exam_id)
    item = get_object_or_404(items_for(attempt), pk=item_id)
    if selected_alternatives is not None:
        try:
            AnswerKey.from_version(item.question_version).grade(
                selected_alternatives, allow_blank=True
            )
        except InvalidSelection as exc:
            raise ValidationError({"selected_alternatives": exc.messages}) from exc
        item.selected_alternatives = selected_alternatives
        field = "selected_alternatives"
    else:
        item.flagged = flagged
        field = "flagged"
    require_time(attempt)
    item.save(update_fields=[field])
    return item


def prepare_exam_start(user):
    """Serialize both start routes inside their creation transaction."""
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    if ExamAttempt.objects.filter(
        user=user, configuration_snapshot__isnull=True, end_date__isnull=True
    ).exists():
        raise GenericError(409, "Já existe um simulado em andamento.", "active_exam")
    previous = open_attempts(user).select_for_update().first()
    if previous is None:
        return
    if previous.deadline is None or previous.deadline > timezone.now():
        raise GenericError(409, "Já existe um simulado em andamento.", "active_exam")
    previous.grade = sum(
        AnswerKey.from_version(item.question_version)
        .grade(item.selected_alternatives, allow_blank=True)
        .points(item.points)
        for item in items_for(previous)
    )
    previous.end_date = previous.deadline
    previous.duration = previous.deadline - previous.start_date
    previous.save(update_fields=["grade", "end_date", "duration"])
