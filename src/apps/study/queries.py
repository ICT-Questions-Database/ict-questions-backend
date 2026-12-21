from django.db.models import F

from apps.questions.models import Question
from utils.enums import Status


def published_questions():
    return Question.objects.filter(
        status=Status.APPROVED,
        current_version__question_id=F("pk"),
    ).select_related("current_version")


def study_questions():
    return (
        published_questions()
        .filter(
            current_version__is_eligible_for_study=True,
        )
        .order_by("created_at", "pk")
    )
