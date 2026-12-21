from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404

from utils.enums import Status
from utils.errors import GenericError

from .evidence import EvidenceSerializer
from .models import Question, QuestionReview
from .serializers import AlternativeSerializer, ReviewQuestionSerializer, check_format
from .versions import publish_locked


class FeedbackSerializer(serializers.Serializer):
    feedback = serializers.CharField(required=False, allow_blank=True, default="")


class RejectionSerializer(FeedbackSerializer):
    feedback = serializers.CharField()


class DuplicateSerializer(FeedbackSerializer):
    duplicate_of = serializers.IntegerField(min_value=1)


class SubmissionHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = QuestionReview
        fields = ["id", "action", "previous_status", "new_status", "feedback", "created_at"]


class ReviewHistorySerializer(SubmissionHistorySerializer):
    class Meta(SubmissionHistorySerializer.Meta):
        fields = SubmissionHistorySerializer.Meta.fields + [
            "actor",
            "duplicate_of",
            "changed_fields",
        ]


class ReviewOptionSerializer(AlternativeSerializer):
    sources = EvidenceSerializer(many=True, read_only=True)

    class Meta(AlternativeSerializer.Meta):
        fields = AlternativeSerializer.Meta.fields + ["sources"]


class ReviewDetailSerializer(ReviewQuestionSerializer):
    author_name = serializers.CharField(source="submitted_by.name", read_only=True, allow_null=True)
    alternatives = ReviewOptionSerializer(many=True, read_only=True)
    reviews = ReviewHistorySerializer(many=True, read_only=True)

    class Meta(ReviewQuestionSerializer.Meta):
        fields = ReviewQuestionSerializer.Meta.fields + ["author_name", "reviews"]


IMPORTED_CORRECTIONS = Q(
    import_key__isnull=False,
    submitted_by__isnull=True,
    status__in=Question.CORRECTABLE,
)


def archive_locked(question, actor):
    """Called after locking an editable submission owned by actor."""
    previous = question.status
    question.status = Status.ARCHIVED
    question.save(update_fields=["status", "updated_at"])
    question.reviews.create(
        actor=actor,
        action=QuestionReview.Action.ARCHIVE,
        created_at=timezone.now(),
        previous_status=previous,
        new_status=Status.ARCHIVED,
    )


Action = QuestionReview.Action
DECISIONS = {
    Action.APPROVE: Status.APPROVED,
    Action.REJECT: Status.REJECTED,
    Action.REQUEST_CHANGES: Status.CHANGES_REQUESTED,
    Action.MARK_DUPLICATE: Status.DUPLICATE,
}


def validate_publication(question):
    try:
        question.full_clean(exclude=["submitted_by", "reviewed_by"], validate_unique=False)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.message_dict) from exc
    if not question.text.strip() or question.weight <= 0:
        raise serializers.ValidationError("Informe enunciado e peso positivo.")
    check_format(question, complete=True)


@transaction.atomic
def transition(*, pk, actor, action, feedback="", duplicate_of=None, imported=False):
    resubmitting = action == Action.RESUBMIT
    questions = Question.objects.select_for_update()
    if imported:
        if not actor.is_staff or not resubmitting:
            raise PermissionDenied()
        questions = questions.filter(import_key__isnull=False, submitted_by__isnull=True)
    elif resubmitting:
        questions = questions.filter(submitted_by=actor)
    elif not actor.is_staff:
        raise PermissionDenied()
    question = get_object_or_404(questions, pk=pk)
    previous = question.status
    expected = Question.CORRECTABLE if resubmitting else (Status.PENDING,)
    if previous not in expected:
        raise GenericError(409, "A questão não está no estado esperado.", "review_conflict")

    if action in (Action.APPROVE, Action.RESUBMIT):
        validate_publication(question)
    if action == Action.MARK_DUPLICATE:
        if not Question.objects.filter(pk=duplicate_of, status=Status.APPROVED).exists():
            raise serializers.ValidationError({"duplicate_of": "Indique uma questão aprovada."})

    now = timezone.now()
    question.status = Status.PENDING if resubmitting else DECISIONS[action]
    question.feedback = feedback
    question.reviewed_by = None if resubmitting else actor
    question.reviewed_at = None if resubmitting else now
    question.save(update_fields=["status", "reviewed_by", "reviewed_at", "feedback", "updated_at"])
    if action == Action.APPROVE:
        publish_locked(question)
    QuestionReview.objects.create(
        question=question,
        actor=actor,
        action=action,
        previous_status=previous,
        new_status=question.status,
        feedback=feedback,
        duplicate_of_id=duplicate_of,
        created_at=now,
    )
    return question
