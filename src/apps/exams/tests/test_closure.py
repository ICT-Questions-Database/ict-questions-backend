from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.db import connections
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase, APITransactionTestCase

from apps.exams.closure import close_owned, expire_due
from apps.exams.generation import generate_exam
from apps.exams.models import ExamAttempt, ExamQuestion
from apps.exams.tasks import expire_exams
from apps.users.models import User

from .factories import seed


class ClosureTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="closure@example.org", is_active=True)
        seed((25, 20, 15))
        cls.exam = generate_exam(user=cls.user, track="cloud", level="hcia")
        cls.finish = reverse("exam-finish", args=[cls.exam.pk])
        cls.abandon = reverse("exam-abandon", args=[cls.exam.pk])

    def setUp(self):
        self.client.force_authenticate(self.user)

    def select(self, single, multiple):
        items = list(
            ExamQuestion.objects.filter(exam_attempt=self.exam)
            .select_related("question_version")
            .order_by("position")
        )
        for row in items[:single] + items[25 : 25 + multiple]:
            row.selected_alternatives = [
                a["id"] for a in row.question_version.content["alternatives"] if a["is_correct"]
            ]
        items[44].selected_alternatives = items[44].alternative_order[:1]
        ExamQuestion.objects.bulk_update(items, ["selected_alternatives"])

    def test_pass_threshold_and_idempotence(self):
        self.select(24, 12)
        response = self.client.post(self.finish)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["closure"], "finished")
        self.assertEqual(self.client.post(self.abandon).data, response.data)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.result["score"], "600.00")
        self.assertTrue(self.exam.result["passed"])
        self.assertEqual(self.exam.result["correct"], 36)
        self.assertEqual(self.exam.result["unanswered"], 23)
        self.assertEqual(self.client.get(reverse("study-question-list")).status_code, 200)

    def test_below_threshold(self):
        self.select(25, 11)
        self.client.post(self.finish)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.result["score"], "598.00")
        self.assertFalse(self.exam.result["passed"])

    def test_abandon_has_no_grade_or_review(self):
        response = self.client.post(self.abandon)
        self.assertEqual(response.data["closure"], "abandoned")
        self.assertEqual(self.client.post(self.finish).data, response.data)
        self.exam.refresh_from_db()
        self.assertIsNone(self.exam.result)

    def test_foreign_owner_and_client_grades(self):
        self.assertEqual(
            self.client.post(self.finish, {"grade": 1000}, format="json").status_code, 400
        )
        self.client.force_authenticate(
            User.objects.create_user(email="other@example.org", is_active=True)
        )
        for url in [self.finish, self.abandon]:
            self.assertEqual(self.client.post(url).status_code, 404)
        self.exam.refresh_from_db()
        self.assertIsNone(self.exam.end_date)

    def expire(self):
        deadline = timezone.now()
        ExamAttempt.objects.filter(pk=self.exam.pk).update(
            start_date=deadline - timedelta(hours=1), deadline=deadline
        )
        return deadline

    def test_late_abandon_is_expiration(self):
        self.select(24, 12)
        deadline = self.expire()
        response = self.client.post(self.abandon)
        self.assertEqual(response.data["closure"], "expired")
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.end_date, deadline)
        self.assertEqual(self.exam.duration, timedelta(hours=1))
        self.assertTrue(self.exam.result["passed"])

    def test_periodic_task_only_expires_due_generated_exams(self):
        self.assertEqual(expire_exams.run(), 0)
        self.expire()
        self.assertEqual(expire_exams.run(), 1)
        self.assertEqual(expire_exams.run(), 0)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.closure, "expired")


class ConcurrentClosureTests(APITransactionTestCase):
    def test_worker_racing_finish(self):
        user = User.objects.create_user(email="race@example.org", is_active=True)
        q = seed((1, 0, 0))[0]
        exam = ExamAttempt.objects.create(
            user=user,
            configuration_snapshot={"passing_score": "600.00"},
            grade=0,
            track="cloud",
            level="hcia",
            deadline=timezone.now(),
        )
        ExamAttempt.objects.filter(pk=exam.pk).update(start_date=exam.deadline - timedelta(hours=1))
        ExamQuestion.objects.create(
            exam_attempt=exam, question=q, question_version=q.current_version, position=1, points=16
        )
        barrier = Barrier(2, timeout=10)

        def run(worker):
            try:
                barrier.wait()
                if worker:
                    return expire_due()
                return close_owned(user, exam.pk, ExamAttempt.Closure.FINISHED).closure
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            worker, manual = pool.map(run, [True, False])
        self.assertIn(worker, [0, 1])
        self.assertEqual(manual, "expired")
        exam.refresh_from_db()
        self.assertEqual(exam.end_date, exam.deadline)
        self.assertEqual(exam.result["unanswered"], 1)
