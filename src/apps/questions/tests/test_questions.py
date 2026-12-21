from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.questions.models import Question
from utils.enums import Level, Status, Track

User = get_user_model()


class QuestionViewSetTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            name="student", email="student@example.com", password="pass123", is_active=True
        )
        self.staff = User.objects.create_user(
            name="admin",
            email="admin@example.com",
            password="pass123",
            is_active=True,
            is_staff=True,
        )
        self.url = "/api/v1/questions/"

        self.payload = {
            "text": "New Q",
            "level": Level.HCIA,
            "has_answer_key": False,
            "question_type": "single_answer",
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
            has_answer_key=False,
            question_type="single_answer",
            weight=1.0,
        )
        self.detail_url = f"/api/v1/questions/{self.question.id}/"

    def auth_as(self, user):
        self.client.force_authenticate(user=user)

    def test_content_requires_authentication(self):
        for url in (
            self.url,
            self.detail_url,
            reverse("my-pending-questions-list"),
            reverse("review-questions-list"),
            reverse("examattempt-list"),
            reverse("examquestion-list"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)
        for url in (
            self.url,
            reverse("alternatives-list"),
            reverse("examattempt-start-exam"),
            reverse("examquestion-list"),
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    self.client.post(url, {}).status_code, status.HTTP_401_UNAUTHORIZED
                )

    def test_list_excludes_pending_questions(self):
        self.auth_as(self.user)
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
        self.assertNotIn("submitted_by", res.data)
        self.assertNotIn("reviewed_by", res.data)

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
        self.payload.update(
            submitted_by=self.staff.pk,
            reviewed_by=self.staff.pk,
            reviewed_at="2026-01-01T00:00:00Z",
            status=Status.APPROVED,
        )
        res = self.client.post(self.url, self.payload)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        question = Question.objects.get(text=self.payload["text"])
        self.assertEqual(question.status, Status.PENDING)
        self.assertEqual(question.submitted_by, self.user)
        self.assertIsNone(question.reviewed_by)
        self.assertIsNone(question.reviewed_at)
        url = reverse("my-pending-questions-detail", args=[question.pk])
        self.assertEqual(self.client.patch(url, self.payload).status_code, status.HTTP_200_OK)
        question.refresh_from_db()
        self.assertEqual(question.submitted_by, self.user)
        self.assertIsNone(question.reviewed_by)
        self.assertEqual(question.status, Status.PENDING)

    def test_other_users_pending_question_is_private(self):
        self.question.status = Status.PENDING
        self.question.submitted_by = self.staff
        self.question.save()
        self.auth_as(self.user)
        url = reverse("my-pending-questions-detail", args=[self.question.pk])
        self.assertEqual(self.client.get(reverse("my-pending-questions-list")).data["results"], [])
        self.assertEqual(self.client.get(self.detail_url).status_code, status.HTTP_404_NOT_FOUND)
        for method in ("get", "patch", "put", "delete"):
            with self.subTest(method=method):
                res = getattr(self.client, method)(url, {})
                self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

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
