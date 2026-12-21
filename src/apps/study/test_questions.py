from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.models import ExamAttempt
from apps.questions.models import Question
from apps.questions.versions import publish_locked
from apps.users.models import User, UserAnswers

from .models import StudyAttempt


class StudyQuestionTests(APITestCase):
    def setUp(self):
        self.student = User.objects.create_user(email="a@example.org", is_active=True)
        self.other = User.objects.create_user(email="b@example.org", is_active=True)
        self.client.force_authenticate(self.student)
        self.url = reverse("study-question-list")
        self.question = self.create()
        self.detail = reverse("study-question-detail", args=[self.question.pk])
        self.answer = reverse("study-answer", args=[self.question.pk])
        self.first, self.second = self.question.alternatives.all()

    def create(self, kind="true_false", track="network", level="hcia"):
        question = Question.objects.create(
            text="TCP?",
            track=track,
            level=level,
            status="approved",
            question_type=kind,
            has_answer_key=True,
        )
        labels = ["True", "False"] if kind == "true_false" else ["Linux A", "Linux B", "C", "D"]
        for position, label in enumerate(labels, 1):
            correct = position == 1 or (kind == "multiple_answer" and position == 2)
            question.alternatives.create(
                text=label,
                position=position,
                is_correct=correct,
                explanation="Published" if correct else "",
                explanation_at=timezone.now() if correct else None,
            )
        publish_locked(question)
        return question

    def submit(self, item, **extra):
        return self.client.post(
            self.answer, {"version": 1, "selected_alternatives": [item.pk], **extra}, format="json"
        )

    def test_hidden_until_confirmed_and_hidden_on_retry(self):
        detail = self.client.get(self.detail).data
        self.assertEqual(
            set(detail),
            {"id", "version", "text", "level", "track", "question_type", "alternatives"},
        )
        self.assertEqual(set(detail["alternatives"][0]), {"id", "text", "position"})
        self.assertEqual(self.client.get(self.url).data["results"], [detail])
        self.assertFalse(StudyAttempt.objects.exists())
        result = self.submit(self.second, version=detail["version"])
        self.assertEqual(result.status_code, 201)
        self.assertFalse(result.data["is_correct"])
        self.assertEqual(result.data["snapshot"]["alternatives"][0]["explanation"], "Published")
        self.assertEqual(self.client.get(self.detail).data, detail)
        self.assertEqual(StudyAttempt.objects.count(), 1)

    def test_personal_filters_use_latest_study_result_only(self):
        urls = [self.url, reverse("questions-list")]

        def check(answered, incorrect):
            for url in urls:
                for state, count in [
                    ("answered", answered),
                    ("unanswered", 1 - answered),
                    ("incorrect", incorrect),
                ]:
                    self.assertEqual(
                        self.client.get(url, {"answer_status": state}).data["count"], count
                    )

        exam = ExamAttempt.objects.create(
            user=self.student, track="network", level="hcia", grade=0, end_date=timezone.now()
        )
        UserAnswers.objects.create(
            user=self.student, exam_attempt=exam, question=self.question, alternative=self.second
        )
        check(0, 0)
        self.submit(self.second)
        check(1, 1)
        self.client.force_authenticate(self.other)
        check(0, 0)
        self.client.force_authenticate(self.student)
        self.submit(self.first)
        StudyAttempt.objects.update(answered_at=timezone.now())
        check(1, 0)
        self.assertEqual(StudyAttempt.objects.count(), 2)
        for url in urls:
            self.assertEqual(self.client.get(url, {"answer_status": "invalid"}).status_code, 400)

    def test_eligibility_applies_before_pagination_and_on_detail(self):
        self.question.alternatives.filter(is_correct=True).update(explanation_at=None)
        invalid = self.create("multiple_answer")
        invalid.alternatives.filter(position=2).update(explanation="   ")
        pending = self.create()
        Question.objects.filter(pk=pending.pk).update(status="pending")
        missing = self.create()
        Question.objects.filter(pk=missing.pk).update(has_answer_key=False)
        broken = self.create("single_answer")
        broken.alternatives.last().delete()
        for changed in (self.question, invalid, missing, broken):
            changed.refresh_from_db()
            publish_locked(changed)
        valid = self.create("multiple_answer")
        result = self.client.get(self.url, {"page_size": 1}).data
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["id"], valid.pk)
        for question in (self.question, invalid, pending, missing, broken):
            self.assertEqual(
                self.client.get(reverse("study-question-detail", args=[question.pk])).status_code,
                404,
            )

    def test_search_filters_and_stable_ordering(self):
        a = self.create("single_answer", "cloud")
        b = self.create("multiple_answer", "computing", "hcip")
        Question.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(days=1))
        params = {
            "search": "linux",
            "track": ["cloud", "computing"],
            "level": ["hcia", "hcip"],
            "question_type": ["single_answer", "multiple_answer"],
        }
        with self.assertNumQueries(3):
            result = self.client.get(self.url, params).data
        self.assertEqual([q["id"] for q in result["results"]], [a.pk, b.pk])
        result = self.client.get(self.url, dict(params, ordering="newest")).data
        self.assertEqual([q["id"] for q in result["results"]], [b.pk, a.pk])
        params.update(ordering="random", seed="round1")
        ordered = self.client.get(self.url, params).data["results"]
        pages = [
            self.client.get(self.url, dict(params, page_size=1, page=p)).data["results"][0]
            for p in (1, 2)
        ]
        self.assertEqual(ordered, pages)
        self.assertEqual({q["id"] for q in pages}, {a.pk, b.pk})
        self.assertEqual(self.client.get(self.url, {"ordering": "invalid"}).status_code, 400)

    def test_answer_with_outdated_version_is_rejected(self):
        version = self.client.get(self.detail).data["version"]
        self.question.level = "hcip"
        self.question.save()
        publish_locked(self.question)
        self.assertEqual(self.submit(self.first, version=version).status_code, 409)
        self.assertFalse(StudyAttempt.objects.exists())

    def test_read_access(self):
        ExamAttempt.objects.create(user=self.student, track="cloud", level="hcia", grade=0)
        for user, status in [(None, 401), (self.student, 403), (self.other, 200)]:
            self.client.force_authenticate(user)
            for url in (self.url, self.detail):
                self.assertEqual(self.client.get(url).status_code, status)

    def test_version_is_required_and_must_be_a_positive_integer(self):
        data = {"selected_alternatives": [self.first.pk]}
        for extra in ({}, {"version": True}, {"version": 0}, {"version": "1"}, {"version": None}):
            result = self.client.post(self.answer, {**data, **extra}, format="json")
            self.assertEqual(result.status_code, 400)
        self.assertFalse(StudyAttempt.objects.exists())

    def test_read_and_grade_only_the_published_version(self):
        Question.objects.filter(pk=self.question.pk).update(text="Unpublished")
        self.question.alternatives.update(text="Unpublished", is_correct=False)
        with self.assertNumQueries(2):
            detail = self.client.get(self.detail).data
        self.assertEqual(detail["text"], self.question.text)
        self.assertEqual(detail["alternatives"][0]["text"], self.first.text)
        with self.assertNumQueries(2):
            consultation = self.client.get(
                reverse("questions-detail", args=[self.question.pk])
            ).data
        self.assertEqual(consultation["text"], self.question.text)
        self.assertEqual(consultation["alternatives"][0]["text"], self.first.text)
        self.assertTrue(self.submit(self.first, version=detail["version"]).data["is_correct"])

    def test_replaced_ineligible_version_returns_conflict_for_original_selection(self):
        self.question.alternatives.update(explanation_at=None)
        publish_locked(self.question)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.submit(self.first, version=1).status_code, 409)
        self.assertEqual(self.submit(self.first, version=2).status_code, 404)
        self.assertFalse(StudyAttempt.objects.exists())

    def test_current_version_must_belong_to_question(self):
        from django.db import IntegrityError, connection, transaction

        other = self.create()
        if connection.vendor == "postgresql":
            with self.assertRaises(IntegrityError), transaction.atomic():
                Question.objects.filter(pk=self.question.pk).update(
                    current_version=other.current_version
                )
        self.assertEqual(self.client.get(self.detail).status_code, 200)
