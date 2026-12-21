from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import (
    CASCADE,
    PROTECT,
    SET_NULL,
    BinaryField,
    BooleanField,
    CharField,
    CheckConstraint,
    DateTimeField,
    DecimalField,
    ForeignKey,
    JSONField,
    Model,
    PositiveIntegerField,
    PositiveSmallIntegerField,
    Q,
    TextChoices,
    TextField,
    UniqueConstraint,
    URLField,
)
from django.utils import timezone

from utils.enums import Level, QuestionType, SourceStatus, Status, Track

from .validation import validate_alternatives


class Question(Model):
    CORRECTABLE = (Status.REJECTED, Status.CHANGES_REQUESTED)
    AUTHOR_EDITABLE = (Status.PENDING, *CORRECTABLE)

    current_version = ForeignKey(
        "QuestionVersion",
        on_delete=PROTECT,
        related_name="+",
        null=True,
        editable=False,
    )
    import_key = CharField(max_length=129, null=True, unique=True, editable=False)  # noqa: DJ001
    submitted_by = ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, blank=True, related_name="user"
    )
    reviewed_by = ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, blank=True, related_name="reviewer"
    )

    text = TextField()
    track = CharField(max_length=16, choices=Track.choices)
    level = CharField(max_length=4, choices=Level.choices)
    status = CharField(choices=Status.choices, default=Status.PENDING)
    weight = DecimalField(max_digits=6, decimal_places=2, default=1)
    feedback = TextField(blank=True, null=True)  # noqa: DJ001
    has_answer_key = BooleanField()
    question_type = CharField(max_length=16, choices=QuestionType.choices)

    created_at = DateTimeField(auto_now_add=True)
    reviewed_at = DateTimeField(blank=True, null=True)
    updated_at = DateTimeField(auto_now=True)

    class Meta:
        db_table = "questions"
        constraints = [
            CheckConstraint(
                condition=Q(question_type__in=QuestionType.values),
                name="valid_question_type",
            ),
        ]

    def log_staff_edit(self, actor, fields):
        if actor.is_staff and fields:
            self.reviews.create(
                actor=actor,
                action=QuestionReview.Action.EDIT,
                created_at=timezone.now(),
                previous_status=self.status,
                new_status=self.status,
                changed_fields=", ".join(sorted(fields)),
            )

    def eligible_alternatives(self, items=None):
        """Validate and return the same options used to build the answer key."""
        if self.status != Status.APPROVED or not self.has_answer_key:
            raise ValidationError("Questão indisponível para correção.", code="ineligible_question")
        if items is None:
            items = list(self.alternatives.all())
        validate_alternatives(self.question_type, self.has_answer_key, items)
        if any(
            not item.explanation.strip() or not item.explanation_at
            for item in items
            if item.is_correct
        ):
            raise ValidationError("Justificativa não publicada.", code="missing_explanation")
        return items

    def is_eligible_for_study(self, items=None):
        try:
            self.eligible_alternatives(items)
        except ValidationError:
            return False
        return True


class Alternative(Model):
    question = ForeignKey(Question, on_delete=CASCADE, related_name="alternatives")
    text = TextField()
    is_correct = BooleanField()
    position = PositiveSmallIntegerField(default=1)
    explanation = TextField(blank=True)
    explanation_by = ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="+"
    )
    explanation_at = DateTimeField(null=True)

    class Meta:
        db_table = "alternatives"
        ordering = ["position", "pk"]
        constraints = [
            UniqueConstraint(fields=["question", "position"], name="unique_alternative_position"),
            CheckConstraint(condition=Q(position__gte=1), name="positive_alternative_position"),
        ]


class CorrectAnswersSources(Model):
    alternative = ForeignKey(Alternative, on_delete=CASCADE, related_name="sources")
    source = URLField(blank=True)
    image = BinaryField(null=True)
    image_type = CharField(max_length=32, blank=True)
    status = CharField(max_length=12, choices=SourceStatus.choices, default=SourceStatus.PENDING)
    submitted_by = ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="+"
    )
    reviewed_by = ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="+"
    )
    reviewed_at = DateTimeField(null=True)
    created_at = DateTimeField(null=True, editable=False)

    class Meta:
        db_table = "correct_answers_sources"
        constraints = [
            CheckConstraint(
                condition=(
                    (Q(image__isnull=True, image_type="") & ~Q(source=""))
                    | (Q(image__isnull=False, source="") & ~Q(image_type=""))
                ),
                name="source_url_or_image",
            ),
        ]


class QuestionReview(Model):
    class Action(TextChoices):
        ARCHIVE = "archive", "Archive"
        APPROVE = "approve", "Approve"
        REJECT = "reject", "Reject"
        REQUEST_CHANGES = "request_changes", "Request changes"
        MARK_DUPLICATE = "mark_duplicate", "Mark duplicate"
        RESUBMIT = "resubmit", "Resubmit"
        EDIT = "edit", "Edit"
        LEGACY = "legacy", "Legacy review"

    question = ForeignKey(Question, on_delete=CASCADE, related_name="reviews")
    actor = ForeignKey(settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="+")
    action = CharField(max_length=20, choices=Action.choices)
    previous_status = CharField(max_length=20, choices=Status.choices, null=True)  # noqa: DJ001
    new_status = CharField(max_length=20, choices=Status.choices)
    feedback = TextField(blank=True)
    duplicate_of = ForeignKey(Question, on_delete=SET_NULL, null=True, related_name="+")
    created_at = DateTimeField(null=True)
    changed_fields = TextField(blank=True)

    class Meta:
        db_table = "question_reviews"
        ordering = ["pk"]


class QuestionReport(Model):
    class State(TextChoices):
        PENDING = "pending", "Pendente"
        RESOLVED = "resolved", "Resolvida"
        DISMISSED = "dismissed", "Improcedente"

    question = ForeignKey(Question, on_delete=CASCADE, related_name="reports")
    reported_by = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=SET_NULL,
        null=True,
        related_name="question_reports",
    )
    description = TextField()
    status = CharField(max_length=12, choices=State.choices, default=State.PENDING)
    created_at = DateTimeField(auto_now_add=True)
    reviewed_by = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=SET_NULL,
        null=True,
        related_name="reviewed_reports",
    )
    resolution = TextField(blank=True)
    reviewed_at = DateTimeField(null=True)

    class Meta:
        constraints = [
            UniqueConstraint(
                fields=["question", "reported_by"],
                condition=Q(status="pending"),
                name="unique_pending_question_report",
            ),
        ]


class QuestionVersion(Model):
    question = ForeignKey(Question, on_delete=PROTECT, related_name="versions")
    version = PositiveIntegerField()
    content = JSONField(editable=False)
    is_eligible_for_study = BooleanField(default=False, editable=False)
    created_at = DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [
            UniqueConstraint(fields=["question", "version"], name="unique_question_version"),
            CheckConstraint(condition=Q(version__gt=0), name="positive_question_version"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Versões publicadas são imutáveis.")
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Versões publicadas são imutáveis.")
