from utils.enums import Status
from .models import QuestionVersion


def published_content(question):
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
            for item in question.alternatives.all()
        ],
    }


def publish_locked(question):
    """Call after the final edit, while holding the question row lock."""
    if question.status != Status.APPROVED:
        return
    content = published_content(question)
    latest = question.versions.order_by("-version").first()
    if latest and latest.content == content:
        return
    QuestionVersion.objects.create(
        question=question, version=latest.version + 1 if latest else 1, content=content,
    )
