from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import get_object_or_404

from apps.questions.grading import AnswerKey, Outcome
from utils.errors import GenericError

from .models import StudyAttempt
from .queries import published_questions


@transaction.atomic
def record_attempt(*, user, question_id, selected_alternatives, version):
    questions = published_questions().select_for_update(of=("self",))
    question = get_object_or_404(questions, pk=question_id)
    latest = question.current_version
    if latest.version != version:
        raise GenericError(409, "A questão mudou. Recarregue antes de responder.", "stale_question")
    if not latest.is_eligible_for_study:
        raise NotFound("Questão indisponível para estudo.")
    key = AnswerKey.from_version(latest)
    try:
        outcome = key.grade(selected_alternatives)
    except DjangoValidationError as exc:
        raise ValidationError({"selected_alternatives": exc.messages}) from exc

    return StudyAttempt.objects.create(
        user=user,
        question=question,
        question_version=latest,
        selected_alternatives=list(selected_alternatives),
        is_correct=outcome == Outcome.CORRECT,
    )
