from utils.enums import Level, Status, Track
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient
from rest_framework import status
from apps.questions.models import Question

User = get_user_model()


class QuestionViewSetTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            name="student", email="student@example.com",
            password="pass123", is_active=True
        )
        self.staff = User.objects.create_user(
            name="admin", email="admin@example.com",
            password="pass123", is_active=True, is_staff=True
        )
        self.url = "/api/v1/questions/"

        self.payload = {
            "text": "New Q",
            "level": Level.HCIA,
            "has_answer": False,
            "has_multiple_answers": False,
            "track": Track.NETWORK,
            "weight": 1.0,
        }

        self.question = Question.objects.create(
            text="What is 2+2?",
            submitted_by=self.user,
            reviewed_by=self.staff,
            level=Level.HCIA,
            status=Status.APPROVED,
            track=Track.COMPUTING,
            has_answer=False,
            has_multiple_answers=False,
            weight=1.0,
        )
        self.detail_url = f"/api/v1/questions/{self.question.id}/"

    def auth_as(self, user):
        self.client.force_authenticate(user=user)

    def test_public_list_excludes_pending_questions(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.json()["results"]), 1)
        self.question.status = Status.PENDING
        self.question.save()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json()["results"], [])

    def test_list_questions_as_user(self):
        self.auth_as(user=self.user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.json()["results"]), 1)

    def test_retrieve_question(self):
        self.auth_as(self.user)
        res = self.client.get(self.detail_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json()["id"], self.question.id)

    def test_list_computing_questions(self):
        self.auth_as(self.user)
        res = self.client.get(self.url, {"track": Track.COMPUTING})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["track"], Track.COMPUTING)

    def test_filter_by_level(self):
        self.auth_as(self.user)
        res = self.client.get(self.url, {"level": Level.HCIA})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertTrue(all(q["level"] == Level.HCIA for q in data["results"]))

    def test_filter_by_text(self):
        self.auth_as(self.user)
        res = self.client.get(self.url, {"text": "2+2"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(len(data["results"]), 1)
        self.assertIn("2+2", data["results"][0]["text"])

    def test_filter_returns_empty(self):
        self.auth_as(self.user)
        res = self.client.get(self.url, {"track": Track.CLOUD})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(len(data["results"]), 0)

    def test_user_submits_pending_question(self):
        self.auth_as(self.user)
        res = self.client.post(self.url, self.payload)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        question = Question.objects.get(text=self.payload["text"])
        self.assertEqual(question.status, Status.PENDING)

    def test_approved_question_is_read_only(self):
        for user in (self.user, self.staff):
            self.auth_as(user)
            for method in ("put", "patch", "delete"):
                with self.subTest(user=user.email, method=method):
                    res = getattr(self.client, method)(self.detail_url, self.payload)
                    self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_review_requires_staff(self):
        self.question.status = Status.PENDING
        self.question.save()
        url = reverse("review-questions-list")
        self.auth_as(self.user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.auth_as(self.staff)
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([q["id"] for q in res.json()["results"]], [self.question.pk])
