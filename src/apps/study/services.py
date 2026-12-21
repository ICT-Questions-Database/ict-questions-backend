from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import get_object_or_404

from apps.questions.grading import AnswerKey, Outcome
from apps.questions.models import Question
from apps.questions.versions import published_content
from utils.enums import Status
from utils.errors import GenericError
from .models import StudyAttempt


@transaction.atomic
def record_attempt(*, user, question_id, selected_alternatives, version=None):
    # Editorial writes lock the question too. Grade and copy the same prefetched options.
    questions = Question.objects.select_for_update().prefetch_related("alternatives")
    question = get_object_or_404(questions, pk=question_id, status=Status.APPROVED)
    latest = question.versions.order_by("-version").first()
    if latest is None or latest.content != published_content(question):
        raise NotFound("Questão indisponível para estudo.")
    if version is not None and latest.version != version:
        raise GenericError(409, "A questão mudou. Recarregue antes de responder.", "stale_question")
    try:
        key = AnswerKey.from_question(question)
    except DjangoValidationError as exc:
        raise NotFound("Questão indisponível para estudo.") from exc
    try:
        outcome = key.grade(selected_alternatives)
    except DjangoValidationError as exc:
        raise ValidationError({"selected_alternatives": exc.messages}) from exc

    return StudyAttempt.objects.create(
        user=user, question=question, question_version=latest,
        selected_alternatives=list(selected_alternatives), is_correct=outcome == Outcome.CORRECT,
    )
