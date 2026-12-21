from django.utils import timezone

from apps.questions.models import Alternative, Question
from apps.questions.versions import publish_initial_versions
from utils.enums import QuestionType


def seed(counts, level="hcia", track="cloud", explained=True):
    questions = Question.objects.bulk_create(
        [
            Question(
                text=f"Item {i}",
                track=track,
                level=level,
                status="approved",
                has_answer_key=True,
                question_type=kind,
            )
            for kind, count in zip(QuestionType.values, counts, strict=True)
            for i in range(count)
        ]
    )
    items = []
    for q in questions:
        options = ["True", "False"] if q.question_type == "true_false" else list("ABCD")
        for position, text in enumerate(options, 1):
            items.append(
                Alternative(
                    question=q,
                    position=position,
                    text=text,
                    is_correct=position == 1
                    or (position == 2 and q.question_type == "multiple_answer"),
                    explanation="Source",
                    explanation_at=timezone.now() if explained else None,
                )
            )
    Alternative.objects.bulk_create(items)
    publish_initial_versions(questions, items)
    return questions
