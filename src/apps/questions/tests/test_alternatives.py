from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.questions.models import Alternative, Question
from utils.enums import Level, Status, Track

User = get_user_model()


class AlternativeViewSetTests(APITestCase):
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

        self.question = Question.objects.create(
            text="What is 2+2?",
            submitted_by=self.user,
            reviewed_by=self.staff,
            level=Level.HCIA,
            status=Status.APPROVED,
            track=Track.COMPUTING,
            has_answer_key=True,
            question_type="single_answer",
            weight=1.0,
        )

        self.alternative = Alternative.objects.create(
            question=self.question,
            text="4",
            is_correct=True,
        )

        self.url = "/api/v1/questions/alternatives/"
        self.detail_url = f"/api/v1/questions/alternatives/{self.alternative.id}/"

        self.payload = {
            "question": self.question.id,
            "text": "3",
            "is_correct": False,
        }

    def test_list_alternatives_as_user(self):
        self.client.force_authenticate(user=self.user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_student_can_write_own_pending_alternatives(self):
        self.question.status = Status.PENDING
        self.question.save()
        self.assert_alternative_writes(self.user)

    def test_staff_can_write_pending_alternatives(self):
        self.question.status = Status.PENDING
        self.question.save()
        self.assert_alternative_writes(self.staff)

    def test_staff_edits_must_keep_approved_question_valid(self):
        self.client.force_authenticate(user=self.staff)
        for position in range(2, 5):
            Alternative.objects.create(
                question=self.question,
                text=f"Option {position}",
                is_correct=False,
                position=position,
            )
        self.assertEqual(self.client.patch(self.detail_url, {"text": "Four"}).status_code, 200)
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 400)
        self.assertEqual(self.client.delete(self.detail_url).status_code, 400)
        self.assertEqual(self.client.patch(self.detail_url, {"is_correct": False}).status_code, 400)
        self.alternative.refresh_from_db()
        self.assertTrue(self.alternative.is_correct)
        self.assertEqual(self.question.alternatives.count(), 4)

    def assert_alternative_writes(self, user):
        self.client.force_authenticate(user=user)

        actions = {
            "POST": (lambda: self.client.post(self.url, self.payload), status.HTTP_201_CREATED),
            "PUT": (
                lambda: self.client.put(self.detail_url, {**self.payload, "text": "5"}),
                status.HTTP_200_OK,
            ),
            "PATCH": (
                lambda: self.client.patch(self.detail_url, {"text": "patched"}),
                status.HTTP_200_OK,
            ),
            "DELETE": (lambda: self.client.delete(self.detail_url), status.HTTP_204_NO_CONTENT),
        }

        for action, (call, expected_status) in actions.items():
            with self.subTest(action=action):
                res = call()
                self.assertEqual(res.status_code, expected_status)

    def test_student_cannot_edit_approved_or_other_pending_alternatives(self):
        self.client.force_authenticate(user=self.user)
        for state, author in ((Status.APPROVED, self.user), (Status.PENDING, self.staff)):
            self.question.status = state
            self.question.submitted_by = author
            self.question.save()
            for method in ("post", "put", "patch", "delete"):
                with self.subTest(state=state, method=method):
                    url = self.url if method == "post" else self.detail_url
                    res = getattr(self.client, method)(url, self.payload)
                    self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Alternative.objects.count(), 1)

    def test_cannot_move_pending_alternative_to_approved_question(self):
        approved_id = self.question.pk
        self.question.pk = None
        self.question.status = Status.PENDING
        self.question.save()
        self.alternative.question = self.question
        self.alternative.save()
        self.client.force_authenticate(user=self.user)
        res = self.client.patch(self.detail_url, {"question": approved_id})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.alternative.refresh_from_db()
        self.assertEqual(self.alternative.question_id, self.question.pk)
