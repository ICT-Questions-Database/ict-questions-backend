from django.urls import reverse
from rest_framework.test import APITestCase

from apps.questions.models import Question, QuestionReport
from apps.users.models import User
from utils.enums import Status


class QuestionReportTests(APITestCase):
    def setUp(self):
        self.student = User.objects.create_user(email="student@example.org", is_active=True)
        self.other = User.objects.create_user(email="other@example.org", is_active=True)
        self.admin = User.objects.create_superuser(email="admin@example.org")
        self.question = Question.objects.create(
            text="TCP?",
            status=Status.APPROVED,
            track="network",
            level="hcia",
            question_type="true_false",
            has_answer_key=False,
        )
        self.url = reverse("questions-report", args=[self.question.pk])
        self.queue = reverse("question-reports-list")
        self.payload = {"description": "Enunciado incompleto"}
        self.decision = {"status": "resolved", "resolution": "Corrigido"}
        self.client.force_authenticate(self.student)

    def submit(self):
        response = self.client.post(self.url, self.payload)
        self.assertEqual(response.status_code, 201, response.data)
        self.detail = reverse("question-reports-detail", args=[response.data["id"]])
        self.resolve = reverse("question-reports-resolve", args=[response.data["id"]])
        return response.data

    def test_access(self):
        self.submit()
        for user, code in [(None, 401), (self.student, 403), (self.other, 403)]:
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.queue).status_code, code)
            self.assertEqual(self.client.get(self.detail).status_code, code)
            self.assertEqual(self.client.post(self.resolve, self.decision).status_code, code)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 401)
        self.assertEqual(QuestionReport.objects.get().status, "pending")

    def test_only_published_and_nonempty(self):
        for data in ({}, {"description": " "}):
            self.assertEqual(self.client.post(self.url, data).status_code, 400)
        Question.objects.update(status=Status.PENDING)
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 404)
        self.assertFalse(QuestionReport.objects.exists())

    def test_identity_and_repeat_reports(self):
        self.payload.update(reported_by=self.other.pk, question=999, **self.decision)
        data = self.submit()
        self.assertNotIn("reported_by", data)
        report = QuestionReport.objects.get()
        self.assertEqual(report.reported_by, self.student)
        self.assertEqual(report.question, self.question)
        self.assertEqual(report.status, "pending")
        self.assertEqual(report.resolution, "")
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 409)
        self.client.force_authenticate(self.other)
        self.submit()
        self.assertEqual(QuestionReport.objects.count(), 2)

    def test_queue_and_final_decision(self):
        self.submit()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.queue).data["count"], 1)
        self.assertEqual(self.client.get(self.queue, {"status": "invalid"}).status_code, 400)
        for data in (
            {"status": "pending", "resolution": "x"},
            {"status": "resolved"},
            {"resolution": "x"},
        ):
            self.assertEqual(self.client.post(self.resolve, data).status_code, 400)
        result = self.client.post(self.resolve, self.decision)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["reviewed_by"], self.admin.pk)
        self.assertIsNotNone(result.data["reviewed_at"])
        self.assertEqual(self.client.get(self.queue).data["count"], 0)
        self.assertEqual(self.client.get(self.queue, {"status": "resolved"}).data["count"], 1)
        dismissal = {"status": "dismissed", "resolution": "Sem erro"}
        self.assertEqual(self.client.post(self.resolve, dismissal).status_code, 409)
        self.assertEqual(self.client.get(self.detail).data["resolution"], "Corrigido")
        self.client.force_authenticate(self.student)
        self.submit()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.resolve, dismissal).data["status"], "dismissed")
        self.question.refresh_from_db()
        self.assertEqual(self.question.status, Status.APPROVED)
        self.assertEqual(self.question.text, "TCP?")
