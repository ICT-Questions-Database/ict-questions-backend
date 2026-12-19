from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model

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
            has_answer=True,
            has_multiple_answers=False,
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

    def test_create_exam_question(self):
        question = self.create_question()
        for user in (self.user, self.admin):
            with self.subTest(user=user.email):
                self.client.force_authenticate(user=user)
                attempt = self.create_attempt()
                payload = {"exam_attempt": attempt.pk, "question": question.pk}
                response = self.client.post(reverse("examquestion-list"), payload, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assertTrue(ExamQuestion.objects.filter(**payload).exists())

    def test_list_exam_questions(self):
        item = ExamQuestion.objects.create(
            exam_attempt=self.create_attempt(), question=self.create_question()
        )
        for user in (self.user, self.admin):
            with self.subTest(user=user.email):
                self.client.force_authenticate(user=user)
                response = self.client.get(reverse("examquestion-list"))
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual([row["id"] for row in response.data], [item.pk])
