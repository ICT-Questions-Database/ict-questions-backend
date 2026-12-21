from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from apps.questions.models import Alternative, CorrectAnswersSources, Question
from utils.enums import Level, Status, Track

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
            question=self.question, text="Alt 1", is_correct=True
        )

        self.source = CorrectAnswersSources.objects.create(
            alternative=self.alternative, source="http://example.com"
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

    def test_approved_question_does_not_expose_original_source(self):
        self.auth_as(self.user)
        res = self.client.get(self.detail_url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.list_url, {"question_id": self.question.pk}).data, [])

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
                expected = (
                    status.HTTP_403_FORBIDDEN if method == "POST" else status.HTTP_404_NOT_FOUND
                )
                self.assertEqual(res.status_code, expected)

    def test_staff_can_write_sources(self):
        self.client.force_authenticate(user=self.staff)

        actions = {
            "POST": (
                lambda: self.client.post(self.list_url, self.payload),
                status.HTTP_201_CREATED,
            ),
            "PUT": (lambda: self.client.put(self.detail_url, self.payload), status.HTTP_200_OK),
            "PATCH": (
                lambda: self.client.patch(self.detail_url, {"source": "https://patched.com"}),
                status.HTTP_200_OK,
            ),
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

    def make_pending(self):
        self.question.status = Status.PENDING
        self.question.save()
        self.auth_as(self.user)

    def upload(self, fmt="PNG"):
        buffer = BytesIO()
        Image.new("RGB", (10, 10)).save(buffer, fmt)
        return SimpleUploadedFile("evidence.png", buffer.getvalue(), "image/png")

    def test_multiple_private_images(self):
        self.make_pending()
        for fmt, mime in (("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")):
            with self.subTest(fmt=fmt):
                response = self.client.post(
                    self.list_url,
                    {
                        "alternative": self.alternative.pk,
                        "image": self.upload(fmt),
                    },
                )
                self.assertEqual(response.status_code, 201, response.data)
                self.assertNotIn("image", response.data)
                self.assertEqual(response.data["image_type"], mime)
                url = reverse("correct-answers-sources-image", args=[response.data["id"]])
                download = self.client.get(url)
                self.assertEqual(download["Content-Type"], mime)
                self.assertIn("no-store", download["Cache-Control"])
                self.assertEqual(download.content, self.upload(fmt).read())
        response = self.client.get(self.list_url, {"question_id": self.question.pk})
        self.assertEqual(len(response.data), 3)
        self.auth_as(None)
        self.assertEqual(self.client.get(url).status_code, 401)
        other = User.objects.create_user(email="other@example.com", is_active=True)
        self.auth_as(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(self.list_url, self.payload).status_code, 403)
        self.auth_as(self.staff)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.question.status = Status.APPROVED
        self.question.save()
        self.auth_as(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_invalid_evidence(self):
        self.make_pending()
        for payload in (
            {},
            {"source": "ftp://example.com/file"},
            {"source": "invalid"},
            {"image": SimpleUploadedFile("fake.jpg", b"invalid", "image/jpeg")},
            {"image": self.upload(), "source": "https://example.com"},
            {"image": SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1))},
        ):
            payload["alternative"] = self.alternative.pk
            self.assertEqual(self.client.post(self.list_url, payload).status_code, 400)
        self.assertEqual(CorrectAnswersSources.objects.count(), 1)

    def test_only_staff_can_validate_and_replacement_resets_review(self):
        self.make_pending()
        res = self.client.post(
            self.list_url,
            {
                **self.payload,
                "status": "validated",
                "submitted_by": self.staff.pk,
            },
        )
        self.assertEqual(res.status_code, 201)
        evidence = CorrectAnswersSources.objects.get(pk=res.data["id"])
        self.assertEqual(evidence.submitted_by, self.user)
        self.assertEqual(evidence.status, "pending")
        url = reverse("correct-answers-sources-review", args=[evidence.pk])
        self.assertEqual(self.client.post(url, {"status": "validated"}).status_code, 403)
        self.auth_as(self.staff)
        self.assertEqual(self.client.post(url, {"status": "pending"}).status_code, 400)
        for decision in ("rejected", "validated"):
            response = self.client.post(url, {"status": decision})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["reviewed_by"], self.staff.pk)
            self.assertEqual(response.data["status"], decision)
            self.assertIsNotNone(response.data["reviewed_at"])
        self.auth_as(self.user)
        detail = reverse("correct-answers-sources-detail", args=[evidence.pk])
        self.assertEqual(self.client.patch(detail, {"image": self.upload()}).status_code, 200)
        evidence.refresh_from_db()
        self.assertEqual(evidence.status, "pending")
        self.assertIsNone(evidence.reviewed_by)
        self.assertIsNone(evidence.reviewed_at)
        self.assertEqual(evidence.source, "")

    def test_only_published_text_is_visible_in_bank(self):
        detail = reverse("questions-detail", args=[self.question.pk])
        url = reverse("alternatives-explanation", args=[self.alternative.pk])
        text = "Two plus two equals four. https://example.org/reference"
        self.auth_as(self.user)
        self.assertEqual(self.client.put(url, {"explanation": text}).status_code, 403)
        self.auth_as(self.staff)
        self.assertEqual(self.client.put(url, {"explanation": text}).status_code, 200)
        self.auth_as(self.user)
        response = self.client.get(detail)
        self.assertEqual(response.data["alternatives"][0]["explanation"], text)
        self.assertNotIn(self.source.source, response.content.decode())
        self.assertNotIn("explanation_by", response.data["alternatives"][0])

    def test_each_correct_alternative_requires_validated_text(self):
        self.question.question_type = "multiple_answer"
        self.question.save()
        for position in range(2, 5):
            Alternative.objects.create(
                question=self.question,
                position=position,
                text=f"Alt {position}",
                is_correct=position == 2,
            )
        self.auth_as(self.staff)
        for item in self.question.alternatives.filter(is_correct=True):
            self.assertFalse(self.question.is_eligible_for_study())
            url = reverse("alternatives-explanation", args=[item.pk])
            self.assertEqual(
                self.client.put(url, {"explanation": "Reviewed text"}).status_code, 200
            )
        self.assertTrue(self.question.is_eligible_for_study())
        self.assertEqual(self.client.put(url, {"explanation": ""}).status_code, 200)
        self.assertFalse(self.question.is_eligible_for_study())

    def test_edit_invalidates_explanation_and_student_cannot_publish(self):
        self.make_pending()
        self.auth_as(self.staff)
        url = reverse("alternatives-explanation", args=[self.alternative.pk])
        self.assertEqual(self.client.put(url, {"explanation": "Verified text"}).status_code, 200)
        self.auth_as(self.user)
        detail = reverse("alternatives-detail", args=[self.alternative.pk])
        result = self.client.patch(detail, {"text": "New text", "explanation": "Injected"})
        self.assertEqual(result.status_code, 200)
        self.alternative.refresh_from_db()
        self.assertEqual(self.alternative.explanation, "")
        self.assertIsNone(self.alternative.explanation_at)

    def test_author_cannot_read_staff_evidence_on_own_submission(self):
        self.make_pending()
        self.auth_as(self.staff)
        result = self.client.post(self.list_url, self.payload)
        self.assertEqual(result.status_code, 201)
        detail = reverse("correct-answers-sources-detail", args=[result.data["id"]])
        self.auth_as(self.user)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
