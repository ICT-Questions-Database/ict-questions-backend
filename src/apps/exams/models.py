from django.db.models import (
    Model,
    ForeignKey,
    FloatField,
    CharField,
    TextChoices,
    DateTimeField,
    DurationField,
    CASCADE,
    SET_NULL
)
from apps.questions.models import Question, Track, Subject
from django.conf import settings


class ExamAttempt(Model):
    class Level(TextChoices):
        HCIA = "hcia", "HCIA"
        HCIP = "hcip", "HCIP"
        HCIE = "hcie", "HCIE"

    user = ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE)
    grade = FloatField()
    track = ForeignKey(Track, on_delete=CASCADE) 
    level = CharField(max_length=4, choices=Level.choices)

    start_date = DateTimeField(auto_now_add=True)
    end_date = DateTimeField(null=True, blank=True)
    duration = DurationField(null=True, blank=True)

    class Meta:
        db_table = "exam_attempts"


class ExamQuestion(Model):
    exam_attempt = ForeignKey(ExamAttempt, on_delete=CASCADE)
    question = ForeignKey(Question, on_delete=CASCADE)
    subject = ForeignKey(Subject, on_delete=SET_NULL, null=True, blank=True)

    class Meta:
        db_table = "exam_questions"
