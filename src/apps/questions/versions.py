from collections import defaultdict

from django.db import transaction

from utils.enums import Status

from .models import Question, QuestionVersion


def published_content(question, items):
    """Only the public fields retained for historical correction."""
    return {
        "text": question.text,
        "track": question.track,
        "level": question.level,
        "question_type": question.question_type,
        "alternatives": [
            {
                "id": item.pk,
                "position": item.position,
                "text": item.text,
                "is_correct": item.is_correct,
                "explanation": item.explanation if item.explanation_at else "",
            }
            for item in items
        ],
    }


def build_version(question, items, number):
    return QuestionVersion(
        question=question,
        version=number,
        content=published_content(question, items),
        is_eligible_for_study=question.is_eligible_for_study(items),
    )


def publish_locked(question):
    """Call after the final edit, while holding the question row lock."""
    if question.status != Status.APPROVED:
        return
    latest = question.current_version
    version = build_version(
        question, list(question.alternatives.all()), latest.version + 1 if latest else 1
    )
    if (
        latest
        and latest.content == version.content
        and latest.is_eligible_for_study == version.is_eligible_for_study
    ):
        return
    version.save()
    question.current_version = version
    question.save(update_fields=["current_version"])


@transaction.atomic
def publish_initial_versions(questions, items):
    """Publish newly inserted, approved questions without rereading the batch."""
    grouped = defaultdict(list)
    for item in items:
        grouped[item.question_id].append(item)
    versions = QuestionVersion.objects.bulk_create(
        [
            build_version(q, sorted(grouped[q.pk], key=lambda item: item.position), 1)
            for q in questions
        ],
        batch_size=250,
    )
    for question, version in zip(questions, versions, strict=True):
        question.current_version = version
    Question.objects.bulk_update(questions, ["current_version"], batch_size=250)
