from django.conf import settings
from django.db import models
from django.db.models import (
    CASCADE,
    CharField,
    DateTimeField,
    DurationField,
    FloatField,
    ForeignKey,
    Model,
)

from apps.questions.models import Question
from utils.enums import Level, QuestionType, Track


class ExamAttempt(Model):
    class Closure(models.TextChoices):
        FINISHED = "finished"
        EXPIRED = "expired"
        ABANDONED = "abandoned"

    closure = CharField(
        max_length=10, choices=Closure.choices, blank=True, default="", editable=False
    )
    result = models.JSONField(null=True, editable=False)
    configuration_snapshot = models.JSONField(null=True, editable=False)
    deadline = DateTimeField(null=True, editable=False)
    user = ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE)
    grade = FloatField()
    track = CharField(max_length=50, choices=Track.choices)
    level = CharField(max_length=4, choices=Level.choices)

    start_date = DateTimeField(auto_now_add=True)
    end_date = DateTimeField(null=True, blank=True)
    duration = DurationField(null=True, blank=True)

    class Meta:
        db_table = "exam_attempts"
        indexes = [
            models.Index(
                fields=["deadline"],
                condition=models.Q(configuration_snapshot__isnull=False, end_date__isnull=True),
                name="pending_exam_deadline",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(configuration_snapshot__isnull=False, end_date__isnull=True),
                name="one_active_generated_exam",
            )
        ]


class ExamQuestion(Model):
    selected_alternatives = models.JSONField(default=list, blank=True)
    flagged = models.BooleanField(default=False)
    question_version = ForeignKey("questions.QuestionVersion", on_delete=models.PROTECT, null=True)
    position = models.PositiveSmallIntegerField(null=True)
    alternative_order = models.JSONField(null=True)
    points = models.DecimalField(max_digits=6, decimal_places=2, null=True)
    exam_attempt = ForeignKey(ExamAttempt, on_delete=CASCADE)
    question = ForeignKey(Question, on_delete=CASCADE)

    class Meta:
        db_table = "exam_questions"
        constraints = [
            models.UniqueConstraint(
                fields=["exam_attempt", "position"], name="unique_exam_position"
            ),
            models.UniqueConstraint(
                fields=["exam_attempt", "question"],
                condition=models.Q(question_version__isnull=False),
                name="unique_generated_exam_question",
            ),
        ]


EXAM_LEVEL_CHOICES = [(item.value, item.label) for item in (Level.HCIA, Level.HCIP)]


class ExamConfiguration(Model):
    track = CharField(max_length=50, choices=Track.choices)
    level = CharField(max_length=4, choices=EXAM_LEVEL_CHOICES)
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=False)
    duration_minutes = models.PositiveIntegerField()
    passing_score = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        ordering = ["track", "level", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["track", "level", "version"], name="unique_exam_version"
            ),
            models.UniqueConstraint(
                fields=["track", "level"],
                condition=models.Q(is_active=True),
                name="unique_active_exam",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    track__in=Track.values,
                    level__in=[Level.HCIA, Level.HCIP],
                    version__gt=0,
                    duration_minutes__gt=0,
                    passing_score__gt=0,
                    passing_score__lte=1000,
                ),
                name="valid_exam_configuration",
            ),
        ]


class ExamQuestionRule(Model):
    configuration = ForeignKey(ExamConfiguration, related_name="rules", on_delete=CASCADE)
    question_type = CharField(max_length=20, choices=QuestionType.choices)
    quantity = models.PositiveIntegerField()
    points = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        ordering = [
            models.Case(
                models.When(question_type=QuestionType.SINGLE_ANSWER, then=0),
                models.When(question_type=QuestionType.MULTIPLE_ANSWER, then=1),
                default=2,
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["configuration", "question_type"], name="unique_exam_rule"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    question_type__in=QuestionType.values, quantity__gt=0, points__gt=0
                ),
                name="valid_exam_rule",
            ),
        ]
