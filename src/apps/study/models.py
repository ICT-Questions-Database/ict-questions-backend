from django.conf import settings
from django.db import models

from apps.questions.models import Question, QuestionVersion


class StudyAttempt(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="study_attempts"
    )
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="study_attempts")
    question_version = models.ForeignKey(QuestionVersion, on_delete=models.PROTECT)
    selected_alternatives = models.JSONField(editable=False)
    is_correct = models.BooleanField(editable=False)
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-answered_at", "-pk"]
        indexes = [
            models.Index(
                fields=["user", "question", "-answered_at", "-id"], name="study_latest_per_question"
            ),
            models.Index(fields=["user", "-answered_at", "-id"], name="study_user_history"),
        ]

    @property
    def snapshot(self):
        return self.question_version.content
