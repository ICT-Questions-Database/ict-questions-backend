from django.utils import timezone

from .models import ExamAttempt


def finish_exam_attempt(attempt: ExamAttempt) -> ExamAttempt:
    """Close an unscored legacy attempt without overwriting its historical grade."""
    now = timezone.now()
    ExamAttempt.objects.filter(
        pk=attempt.pk, end_date__isnull=True, configuration_snapshot__isnull=True
    ).update(end_date=now, duration=now - attempt.start_date)
    attempt.refresh_from_db()
    return attempt
