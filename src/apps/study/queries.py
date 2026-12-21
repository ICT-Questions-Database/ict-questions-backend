from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.db.models.functions import Lower, Trim

from apps.questions.models import Alternative, Question, QuestionVersion
from utils.enums import QuestionType, Status


def study_questions():
    """Apply eligibility before pagination, including on the detail route."""
    latest = QuestionVersion.objects.filter(question_id=OuterRef("pk")).order_by("-version")
    options = (
        Alternative.objects.filter(question_id=OuterRef("pk"))
        .annotate(label=Lower(Trim("text")))
        .values("question_id")
        .annotate(
            total=Count("pk"),
            distinct_labels=Count("label", distinct=True),
            empty=Count("pk", filter=Q(text__regex=r"^\s*$")),
            correct=Count("pk", filter=Q(is_correct=True)),
            unpublished=Count("pk", filter=Q(is_correct=True) & (
                Q(explanation_at__isnull=True) | Q(explanation__regex=r"^\s*$")
            )),
            boolean_labels=Count("pk", filter=Q(label__in=["true", "false"])),
        )
        .filter(unpublished=0, empty=0)
    )
    four = options.filter(total=4, distinct_labels=4)
    boolean = options.filter(total=2, distinct_labels=2, boolean_labels=2, correct=1)
    return (
        Question.objects.filter(status=Status.APPROVED, has_answer_key=True)
        .filter(
            Q(question_type=QuestionType.SINGLE_ANSWER) & Exists(four.filter(correct=1))
            | Q(question_type=QuestionType.MULTIPLE_ANSWER) & Exists(four.filter(correct__gte=2))
            | Q(question_type=QuestionType.TRUE_FALSE) & Exists(boolean)
        )
        .annotate(version=Subquery(latest.values("version")[:1]))
        .filter(version__isnull=False)
        .prefetch_related("alternatives")
        .order_by("created_at", "pk")
    )
