from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.exams.models import ExamAttempt, ExamQuestion
from apps.questions.models import Question

User = get_user_model()


class ExamQuestionAPITestCase(APITestCase):
    def setUp(self):
        # Cria usuário comum
        self.user = User.objects.create_user(
            email="normal@example.com",
            password="123456",
            is_staff=False,
            name="Normal User",
            is_active=True,
        )

        # Cria usuário admin
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="123456",
            is_staff=True,
            name="Admin User",
            is_active=True,
        )

    def create_question(self):
        return Question.objects.create(
            text="Pergunta teste",
            level="hcia",
            has_answer_key=True,
            question_type="single_answer",
            track="cloud",
            status="approved",
            weight=1.0,
            submitted_by=self.user,
        )

    def create_attempt(self):
        return ExamAttempt.objects.create(
            user=self.user,
            grade=0.0,
            track="cloud",
            level="hcia",
        )

    def test_only_staff_can_link_questions_to_own_attempts(self):
        attempt = self.create_attempt()
        payload = {"exam_attempt": attempt.pk, "question": self.create_question().pk}
        url = reverse("examquestion-list")
        for user in (self.user, self.admin):
            with self.subTest(user=user.email):
                self.client.force_authenticate(user=user)
                self.assertEqual(
                    self.client.post(url, payload).status_code, status.HTTP_403_FORBIDDEN
                )
        self.assertFalse(ExamQuestion.objects.exists())
        attempt.user = self.admin
        attempt.save()
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.post(url, payload).status_code, status.HTTP_201_CREATED)
        self.assertTrue(ExamQuestion.objects.filter(**payload).exists())

    def test_exam_question_list_and_detail_are_private(self):
        item = ExamQuestion.objects.create(
            exam_attempt=self.create_attempt(), question=self.create_question()
        )
        url = reverse("examquestion-detail", args=[item.pk])
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse("examquestion-list"))
        self.assertEqual([row["id"] for row in response.data], [item.pk])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(reverse("examquestion-list")).data, [])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)
        attempt = item.exam_attempt
        detail = reverse("examattempt-detail", args=[attempt.pk])
        finish = reverse("examattempt-finish-exam", args=[attempt.pk])
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(finish, {"grade": 10}).status_code, status.HTTP_404_NOT_FOUND
        )
        attempt.refresh_from_db()
        self.assertIsNone(attempt.end_date)
