from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.generics import get_object_or_404

from apps.questions.grading import AnswerKey, Outcome

from .models import ExamAttempt, ExamQuestion


def generated_attempts():
    return ExamAttempt.objects.filter(configuration_snapshot__isnull=False)


def open_attempts(user):
    return generated_attempts().filter(user=user, end_date__isnull=True)


def items_for(attempt):
    return (
        ExamQuestion.objects.filter(exam_attempt=attempt)
        .select_related("question_version")
        .order_by("position")
    )


def outcome_for(item):
    return AnswerKey.from_version(item.question_version).grade(
        item.selected_alternatives, allow_blank=True
    )


def score_exam(attempt):
    blocks = {}
    for item in items_for(attempt):
        kind = item.question_version.content["question_type"]
        block = blocks.setdefault(
            kind,
            {
                "question_type": kind,
                "total": 0,
                "correct": 0,
                "unanswered": 0,
                "score": Decimal("0.00"),
                "possible": Decimal("0.00"),
            },
        )
        outcome = outcome_for(item)
        block["total"] += 1
        block["correct"] += int(outcome == Outcome.CORRECT)
        block["unanswered"] += int(outcome == Outcome.UNANSWERED)
        block["score"] += outcome.points(item.points)
        block["possible"] += item.points
    result = {
        key: sum(block[key] for block in blocks.values())
        for key in ("total", "correct", "unanswered", "score", "possible")
    }
    result["passed"] = result["score"] >= Decimal(attempt.configuration_snapshot["passing_score"])
    result["blocks"] = list(blocks.values())
    for row in [result, *result["blocks"]]:
        for key in ("score", "possible"):
            row[key] = format(row[key], ".2f")
    return result


def close_locked(attempt, action=None):
    """The caller holds the attempt row lock. Without an action only expire due exams."""
    if attempt.end_date is not None:
        return attempt
    now = timezone.now()
    if attempt.deadline <= now:
        attempt.closure = ExamAttempt.Closure.EXPIRED
        attempt.end_date = attempt.deadline
    elif action is None:
        return attempt
    else:
        attempt.closure = action
        attempt.end_date = now
    attempt.duration = attempt.end_date - attempt.start_date
    if attempt.closure != ExamAttempt.Closure.ABANDONED:
        attempt.result = score_exam(attempt)
        # Preserve the legacy numeric grade. All decisions use the decimal snapshot.
        attempt.grade = Decimal(attempt.result["score"])
    attempt.save(update_fields=["closure", "end_date", "duration", "result", "grade"])
    return attempt


@transaction.atomic
def close_owned(user, exam_id, action=None):
    attempt = get_object_or_404(generated_attempts().select_for_update(), user=user, pk=exam_id)
    return close_locked(attempt, action)


def expire_due(*, user=None, limit=100):
    due = generated_attempts().filter(end_date__isnull=True, deadline__lte=timezone.now())
    if user is not None:
        due = due.filter(user=user)
    count = 0
    for pk in due.order_by("deadline", "pk").values_list("pk", flat=True)[:limit]:
        with transaction.atomic():
            attempt = due.select_for_update().filter(pk=pk).first()
            if attempt:
                close_locked(attempt)
                count += 1
    return count
