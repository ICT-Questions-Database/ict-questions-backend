from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.generation import generate_exam
from apps.exams.models import ExamAttempt, ExamConfiguration, ExamQuestion
from apps.questions.versions import publish_locked
from apps.users.models import User

from .factories import seed


class ResultTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="results@example.org", is_active=True)
        cls.other = User.objects.create_user(email="other@example.org", is_active=True)
        seed((63, 50, 37), level="hcip")
        cls.selection = {"track": "cloud", "level": "hcip"}
        cls.exam = generate_exam(user=cls.user, **cls.selection)
        cls.item = ExamQuestion.objects.get(exam_attempt=cls.exam, position=64)
        cls.item.selected_alternatives = [
            a["id"] for a in cls.item.question_version.content["alternatives"] if a["is_correct"]
        ]
        cls.item.flagged = True
        cls.item.save()
        cls.results = reverse("exam-results", args=[cls.exam.pk])
        cls.review = reverse("exam-review", args=[cls.exam.pk])
        cls.detail = reverse("exam-review-detail", args=[cls.exam.pk, cls.item.pk])
        cls.finish = reverse("exam-finish", args=[cls.exam.pk])
        cls.history = reverse("exam-start")

    def setUp(self):
        self.client.force_authenticate(self.user)

    def test_frozen_content_and_decimal_scores(self):
        question = self.item.question
        question.text = "Updated"
        question.save()
        question.alternatives.update(explanation="New explanation")
        publish_locked(question)
        ExamConfiguration.objects.filter(**self.selection).update(passing_score=1)
        self.client.post(self.finish)
        response = self.client.get(self.results)
        self.assertEqual(response.status_code, 200, response.data)
        result = response.data["result"]
        self.assertEqual(result["score"], "7.20")
        self.assertEqual(result["possible"], "1000.00")
        self.assertFalse(result["passed"])
        self.assertEqual(result["correct"], 1)
        self.assertEqual(result["total"], 150)
        self.assertEqual(result["unanswered"], 149)
        self.assertEqual([b["total"] for b in result["blocks"]], [63, 50, 37])
        self.assertEqual(result["blocks"][1]["score"], "7.20")
        data = self.client.get(self.review).data
        self.assertEqual(len(data), 150)
        self.assertEqual(data[0]["outcome"], "unanswered")
        detail = self.client.get(self.detail).data
        self.assertEqual(detail, data[63])
        self.assertEqual(detail["earned"], "7.20")
        self.assertTrue(detail["flagged"])
        self.assertEqual(detail["text"], self.item.question_version.content["text"])
        self.assertEqual(detail["selected_alternatives"], self.item.selected_alternatives)
        self.assertEqual([a["id"] for a in detail["alternatives"]], self.item.alternative_order)
        for option in detail["alternatives"]:
            self.assertEqual(set(option), {"id", "text", "explanation", "is_correct"})
            self.assertEqual(option["explanation"], "Source")
        entry = self.client.get(self.history).data["results"][0]
        self.assertEqual(entry["score"], "7.20")
        self.assertFalse(entry["passed"])

    def test_history_excludes_active_and_abandonment_has_no_score(self):
        self.assertEqual(self.client.get(self.history).data["count"], 0)
        self.assertEqual(self.client.get(self.results).status_code, 409)
        self.client.post(reverse("exam-abandon", args=[self.exam.pk]))
        entry = self.client.get(self.history).data["results"][0]
        self.assertEqual(entry["closure"], "abandoned")
        self.assertIsNone(entry["score"])
        self.assertIsNone(entry["passed"])
        for url in [self.results, self.review, self.detail]:
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_no_previous_solutions_during_new_attempt(self):
        self.client.post(self.finish)
        other = generate_exam(user=self.user, **self.selection)
        for url in [self.review, self.detail]:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.post(reverse("exam-abandon", args=[other.pk]))
        foreign = ExamQuestion.objects.filter(exam_attempt=other).first()
        url = reverse("exam-review-detail", args=[self.exam.pk, foreign.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_other_users_cannot_access_history_or_results(self):
        self.client.post(self.finish)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.history).data["count"], 0)
        for url in [self.results, self.review, self.detail]:
            self.assertEqual(self.client.get(url).status_code, 404)

    def check_expiration(self, url):
        deadline = timezone.now()
        ExamAttempt.objects.filter(pk=self.exam.pk).update(
            deadline=deadline, start_date=deadline - timedelta(hours=2)
        )
        self.assertEqual(self.client.get(url).status_code, 200)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.closure, "expired")
        self.assertEqual(self.exam.duration, timedelta(hours=2))
        self.assertEqual(self.exam.result["score"], "7.20")

    def test_result_expires_without_worker(self):
        self.check_expiration(self.results)

    def test_history_expires_without_worker(self):
        self.check_expiration(self.history)

    def test_expiration_before_result_snapshots(self):
        ExamAttempt.objects.filter(pk=self.exam.pk).update(
            closure="expired", grade=7.2, end_date=self.exam.deadline, duration=timedelta(hours=2)
        )
        entry = self.client.get(self.history).data["results"][0]
        self.assertEqual(entry["score"], "7.20")
        self.assertFalse(entry["passed"])
        self.assertEqual(self.client.get(self.results).data["result"]["score"], "7.20")
