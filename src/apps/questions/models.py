from django.conf import settings

from django.db.models import (
    Model,
    ForeignKey,
    DateTimeField,
    DecimalField,
    CharField,
    TextField,
    URLField,
    TextChoices,
    BooleanField,
    SET_NULL,
    CASCADE,
)

class Track(Model):
    name = CharField(max_length=16, unique=True)
    display_name = CharField(max_length=50)

    def __str__(self):
        return self.display_name

    class Meta:
        db_table = "tracks"

class Subject(Model):
    name = CharField(max_length=64)
    track = ForeignKey(Track, on_delete=CASCADE, related_name="subjects")

    class Meta:
        db_table = "subjects"

class Question(Model):
    class Level(TextChoices):
        HCIA = "HCIA"
        HCIP = "HCIP"
        HCIE = "HCIE"

    submitted_by = ForeignKey(settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="submitted_questions")
    reviewed_by = ForeignKey(settings.AUTH_USER_MODEL, on_delete=SET_NULL, null=True, related_name="reviewed_questions")

    text = TextField()
    level = CharField(max_length=4, choices=Level.choices)
    has_answer = BooleanField()
    has_multiple_answers = BooleanField()
    track = ForeignKey(Track, on_delete=CASCADE)
    weight = DecimalField(max_digits=6, decimal_places=2)
    subject = ForeignKey(Subject, on_delete=SET_NULL, null=True, blank=True, related_name="questions")

    approved_at = DateTimeField(auto_now_add=True)
    last_update = DateTimeField(auto_now=True)

    class Meta:
        db_table = "questions"


class Alternative(Model):
    question = ForeignKey(Question, on_delete=CASCADE, related_name="alternatives")
    text = TextField()
    is_correct = BooleanField()

    class Meta:
        db_table = "alternatives"


class CorrectAnswersSources(Model):
    alternative = ForeignKey(Alternative, on_delete=CASCADE, related_name="sources")
    source = URLField()

    class Meta:
        db_table = "correct_answers_sources"
