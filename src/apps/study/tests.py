from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.models import ExamAttempt
from apps.questions.models import Question
from apps.questions.versions import publish_locked
from apps.users.models import User
from utils.enums import Status

from .models import StudyAttempt


class StudyAttemptTests(APITestCase):
    def setUp(self):
        self.student = User.objects.create_user(email="student@example.org", is_active=True)
        self.other = User.objects.create_superuser(email="other@example.org")
        self.client.force_authenticate(self.student)
        self.question = Question.objects.create(
            text="TCP is connection-oriented.",
            track="network",
            level="hcia",
            question_type="true_false",
            has_answer_key=True,
            status=Status.APPROVED,
            submitted_by=self.other,
            reviewed_by=self.other,
        )
        self.correct = self.question.alternatives.create(
            text="True",
            position=1,
            is_correct=True,
            explanation="Published",
            explanation_at=timezone.now(),
            explanation_by=self.other,
        )
        self.correct.sources.create(source="https://example.org/private")
        self.wrong = self.question.alternatives.create(
            text="False",
            position=2,
            is_correct=False,
            explanation="Draft",
        )
        publish_locked(self.question)
        self.url = reverse("study-answer", args=[self.question.pk])
        self.history = reverse("study-attempt-list")

    def answer(self, selection, **extra):
        return self.client.post(
            self.url, {"version": 1, "selected_alternatives": selection, **extra}, format="json"
        )

    def record(self):
        result = self.answer([self.wrong.pk], user=self.other.pk, is_correct=True, snapshot={})
        self.assertEqual(result.status_code, 201, result.data)
        self.assertFalse(result.data["is_correct"])
        return reverse("study-attempt-detail", args=[result.data["id"]])

    def test_confirmations_append_and_order_ties_by_id(self):
        self.record()
        result = self.answer([self.correct.pk])
        self.assertTrue(result.data["is_correct"])
        StudyAttempt.objects.update(answered_at=timezone.now())
        with self.assertNumQueries(3):
            history = self.client.get(self.history)
        self.assertEqual(history.data["count"], 2)
        entries = history.data["results"]
        self.assertEqual([item["is_correct"] for item in entries], [True, False])
        self.assertEqual(entries[1]["selected_alternatives"], [self.wrong.pk])
        self.assertEqual(StudyAttempt.objects.filter(user=self.student).count(), 2)

    def test_preserves_only_published_content_after_edits(self):
        detail = self.record()
        original = self.client.get(detail).json()
        self.question.alternatives.all().delete()
        Question.objects.update(text="Changed", track="cloud", status=Status.ARCHIVED)
        self.assertEqual(self.client.get(detail).json(), original)
        saved = StudyAttempt.objects.get().snapshot
        self.assertEqual(saved, original["snapshot"])
        self.assertEqual(saved["text"], self.question.text)
        self.assertEqual(saved["track"], "network")
        first, second = saved["alternatives"]
        self.assertEqual(first["explanation"], "Published")
        self.assertTrue(first["is_correct"])
        self.assertEqual(second["explanation"], "")
        self.assertNotIn("sources", first)
        self.assertNotIn("explanation_by", first)
        self.assertNotIn("submitted_by", saved)

    def test_invalid_selection_never_records_an_attempt(self):
        pk = self.correct.pk
        for selection in ([], None, [True], [str(pk)], [pk, pk], [pk, self.wrong.pk], [pk + 500]):
            with self.subTest(selection=selection):
                self.assertEqual(self.answer(selection).status_code, 400)
        self.assertFalse(StudyAttempt.objects.exists())

    def test_ineligible_questions_do_not_disclose_solution(self):
        for state, has_key in (
            (Status.PENDING, True),
            (Status.APPROVED, False),
            (Status.APPROVED, True),
        ):
            Question.objects.update(status=state, has_answer_key=has_key)
            if state == Status.APPROVED and has_key:
                self.question.alternatives.update(explanation_at=None)
            self.question.refresh_from_db()
            publish_locked(self.question)
            self.assertEqual(
                self.answer(
                    [self.correct.pk], version=self.question.current_version.version
                ).status_code,
                404,
            )
        self.assertFalse(StudyAttempt.objects.exists())

    def test_history_is_read_only_and_private_even_for_staff(self):
        detail = self.record()
        self.assertEqual(self.client.patch(detail, {}).status_code, 405)
        self.assertEqual(self.client.delete(detail).status_code, 405)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.history).data["count"], 0)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.history).status_code, 401)
        self.assertEqual(self.client.get(detail).status_code, 401)
        self.assertEqual(self.answer([self.correct.pk]).status_code, 401)

    def test_active_exam_blocks_answers_and_history_for_its_owner(self):
        detail = self.record()
        exam = ExamAttempt.objects.create(user=self.student, grade=0, track="cloud", level="hcia")
        self.assertEqual(self.client.get(self.history).status_code, 403)
        self.assertEqual(self.client.get(detail).status_code, 403)
        self.assertEqual(self.answer([self.correct.pk]).status_code, 403)
        self.assertEqual(StudyAttempt.objects.count(), 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.answer([self.correct.pk]).status_code, 201)
        self.client.force_authenticate(self.student)
        exam.end_date = timezone.now()
        exam.save()
        self.assertEqual(self.client.get(detail).status_code, 200)

    def test_users_share_a_version_and_keep_prior_corrections(self):
        detail = self.record()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.answer([self.correct.pk]).status_code, 201)
        self.assertEqual(self.question.versions.count(), 1)
        self.assertEqual(
            StudyAttempt.objects.values("question_version_id").distinct().order_by().count(), 1
        )
        review = reverse("review-questions-detail", args=[self.question.pk])
        self.assertEqual(self.client.patch(review, {"level": "hcip"}).status_code, 200)
        self.assertEqual(self.question.versions.count(), 2)
        self.assertEqual(
            self.answer([self.correct.pk], version=2).data["snapshot"]["level"], "hcip"
        )
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(detail).data["snapshot"]["level"], "hcia")
        self.assertEqual(self.question.versions.count(), 2)
        self.assertEqual(StudyAttempt.objects.first().question_version.version, 2)

    def test_evidence_and_noop_do_not_publish_new_versions(self):
        self.client.force_authenticate(self.other)
        source = self.correct.sources.get()
        review = reverse("correct-answers-sources-review", args=[source.pk])
        self.assertEqual(self.client.post(review, {"status": "validated"}).status_code, 200)
        url = reverse("alternatives-explanation", args=[self.correct.pk])
        self.assertEqual(self.client.put(url, {"explanation": "Published"}).status_code, 200)
        self.assertEqual(self.question.versions.count(), 1)
        self.assertEqual(self.client.put(url, {"explanation": "Revised"}).status_code, 200)
        self.assertEqual(self.question.versions.count(), 2)
        self.assertEqual(
            self.question.versions.get(version=2).content["alternatives"][0]["explanation"],
            "Revised",
        )

    def test_version_is_immutable(self):
        from django.core.exceptions import ValidationError
        from django.db import DatabaseError, connection, transaction

        version = self.question.versions.get()
        version.content = {}
        with self.assertRaises(ValidationError):
            version.save()
        with self.assertRaises(ValidationError):
            version.delete()
        if connection.vendor == "postgresql":
            with self.assertRaises(DatabaseError), transaction.atomic():
                self.question.versions.update(content={})
            with self.assertRaises(DatabaseError), transaction.atomic():
                self.question.versions.all().delete()
        version.refresh_from_db()
        self.assertEqual(version.content["text"], self.question.text)
