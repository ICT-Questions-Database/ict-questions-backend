from django.conf import settings

from django.db.models import (
    Model,
    CheckConstraint,
    Q,
    UniqueConstraint,
    PositiveSmallIntegerField,
    ForeignKey,
    DateTimeField,
    DecimalField,
    CharField,
    TextField,
    URLField,
    BooleanField,
    SET_NULL,
    CASCADE,
)
from utils.enums import Level, QuestionType, Status, Track


class Question(Model):
    submitted_by = ForeignKey(settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, blank=True, related_name="user")
    reviewed_by = ForeignKey(settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, blank=True, related_name="reviewer")

    text = TextField()
    track = CharField(max_length=16, choices=Track.choices)
    level = CharField(max_length=4, choices=Level.choices)
    status = CharField(choices=Status.choices, default=Status.PENDING)
    weight = DecimalField(max_digits=6, decimal_places=2, default=1)
    feedback = TextField(blank=True, null=True)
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


class Alternative(Model):
    question = ForeignKey(Question, on_delete=CASCADE, related_name="alternatives")
    text = TextField()
    is_correct = BooleanField()
    position = PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = "alternatives"
        ordering = ["position", "pk"]
        constraints = [
            UniqueConstraint(fields=["question", "position"], name="unique_alternative_position"),
            CheckConstraint(condition=Q(position__gte=1), name="positive_alternative_position"),
        ]


class CorrectAnswersSources(Model):
    alternative = ForeignKey(Alternative, on_delete=CASCADE, related_name="sources")
    source = URLField()

    class Meta:
        db_table = "correct_answers_sources"
