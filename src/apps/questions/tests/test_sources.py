from django.urls import reverse
from utils.enums import Level, Status, Track
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status
from apps.questions.models import Question, Alternative, CorrectAnswersSources

User = get_user_model()


class CorrectAnswersSourcesViewSetTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            name="testuser", email="testuser@example.com", password="testpass", is_active=True
        )

        self.question = Question.objects.create(
            submitted_by=self.user,
            reviewed_by=self.user,
            text="What is 2+2",
            level=Level.HCIA,
            status=Status.APPROVED,
            has_answer_key=True,
            question_type="single_answer",
            track=Track.CLOUD,
            weight=1.0,
        )

        self.alternative = Alternative.objects.create(
            question=self.question,
            text="Alt 1",
            is_correct=True
        )

        self.source = CorrectAnswersSources.objects.create(
            alternative=self.alternative,
            source="http://example.com"
        )

        self.staff = User.objects.create_user(
            name="Admin", email="admin@example.com", is_active=True, is_staff=True
        )
        self.list_url = reverse("correct-answers-sources-list")
        detail = reverse("correct-answers-sources-detail", args=[self.source.pk])
        self.detail_url = f"{detail}?question_id={self.question.pk}"
        self.payload = {"alternative": self.alternative.pk, "source": "https://new.com"}

    def auth_as(self, user):
        self.client.force_authenticate(user=user)

    def test_requires_authentication_on_detail(self):
        res = self.client.get(self.detail_url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_without_question_returns_empty(self):
        self.auth_as(self.user)
        res = self.client.get(self.list_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, [])

    def test_retrieve_source_for_question(self):
        self.auth_as(self.user)
        res = self.client.get(self.detail_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], self.source.pk)

    def test_non_staff_cannot_crud(self):
        self.auth_as(self.user)

        actions = {
            "POST": lambda: self.client.post(self.list_url, self.payload),
            "DELETE": lambda: self.client.delete(self.detail_url),
            "PUT": lambda: self.client.put(self.detail_url, data={"source": "http://new.com"}),
            "PATCH": lambda: self.client.patch(self.detail_url, data={"source": "http://new.com"}),
        }

        for method, func in actions.items():
            with self.subTest(method=method):
                res = func()
                self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


    def test_staff_can_write_sources(self):
        self.client.force_authenticate(user=self.staff)

        actions = {
            "POST": (lambda: self.client.post(self.list_url, self.payload), status.HTTP_201_CREATED),
            "PUT": (lambda: self.client.put(self.detail_url, self.payload), status.HTTP_200_OK),
            "PATCH": (lambda: self.client.patch(self.detail_url, {"source": "https://patched.com"}), status.HTTP_200_OK),
            "DELETE": (lambda: self.client.delete(self.detail_url), status.HTTP_204_NO_CONTENT),
        }

        for action, (call, expected_status) in actions.items():
            with self.subTest(action=action):
                res = call()
                self.assertEqual(res.status_code, expected_status)

    def test_another_students_pending_sources_are_private(self):
        self.question.status = Status.PENDING
        self.question.submitted_by = self.staff
        self.question.save()
        self.auth_as(self.user)
        res = self.client.get(self.list_url, {"question_id": self.question.pk})
        self.assertEqual(res.data, [])
        self.assertEqual(self.client.get(self.detail_url).status_code, status.HTTP_404_NOT_FOUND)
        self.auth_as(self.staff)
        self.assertEqual(self.client.get(self.detail_url).status_code, status.HTTP_200_OK)
