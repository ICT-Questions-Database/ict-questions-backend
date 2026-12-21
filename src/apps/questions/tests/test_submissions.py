import json
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from apps.questions.models import Alternative, CorrectAnswersSources, Question
from apps.users.models import User
from utils.enums import Status


class SubmissionTests(APITestCase):
    def setUp(self):
        self.author = User.objects.create_user(email="author@example.com", is_active=True)
        self.admin = User.objects.create_superuser(email="admin@example.com")
        self.client.force_authenticate(self.author)
        self.url = reverse("questions-list")
        self.mine = reverse("my-submissions-list")
        self.payload = {
            "text": "Which protocol resolves names?",
            "track": "network",
            "level": "hcia",
            "question_type": "single_answer",
            "has_answer_key": True,
            "alternatives": [
                {
                    "text": "DNS",
                    "is_correct": True,
                    "sources": [
                        {"source": "https://example.com/first"},
                        {"source": "https://example.com/second"},
                    ],
                },
                {"text": "FTP"},
                {"text": "SSH"},
                {"text": "SNMP"},
            ],
        }

    def submit(self):
        return self.client.post(self.url, self.payload, format="json")

    def image(self, color):
        buf = BytesIO()
        Image.new("RGB", (2, 2), color).save(buf, "PNG")
        return SimpleUploadedFile("upload.png", buf.getvalue(), "image/png")

    def upload(self, images):
        return self.client.post(
            self.url,
            {
                "payload": json.dumps(self.payload),
                "images": images,
            },
            format="multipart",
        )

    def test_nested_submission_ignores_forged_ownership_and_review(self):
        self.payload.update(
            submitted_by=self.admin.pk, status="approved", reviewed_by=self.admin.pk
        )
        option = self.payload["alternatives"][0]
        option.update(position=4, explanation="Forged")
        option["sources"][0].update(status="validated", submitted_by=self.admin.pk)
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        question = Question.objects.get()
        self.assertEqual(question.submitted_by, self.author)
        self.assertIsNone(question.reviewed_by)
        self.assertEqual(question.status, Status.PENDING)
        self.assertEqual([row["position"] for row in response.data["alternatives"]], [1, 2, 3, 4])
        dns = question.alternatives.get(text="DNS")
        self.assertEqual(dns.explanation, "")
        self.assertEqual(dns.sources.filter(submitted_by=self.author, status="pending").count(), 2)
        self.assertNotIn("sources", response.data["alternatives"][0])
        self.assertEqual(self.client.get(self.url).data["count"], 0)

    def test_staff_still_requires_review(self):
        self.client.force_authenticate(self.admin)
        self.payload["question_type"] = "multiple_answer"
        self.payload["alternatives"][1]["is_correct"] = True
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Question.objects.get().status, Status.PENDING)
        self.assertEqual(Alternative.objects.filter(is_correct=True).count(), 2)

    def test_unknown_key_without_evidence(self):
        self.payload.update(has_answer_key=False, alternatives=[{"text": x} for x in "ABCD"])
        self.assertEqual(self.submit().status_code, 201)
        self.assertFalse(Alternative.objects.filter(is_correct=True).exists())
        self.assertFalse(CorrectAnswersSources.objects.exists())

    def test_true_false_with_url_and_images(self):
        self.payload.update(
            question_type="true_false",
            alternatives=[
                {
                    "text": "True",
                    "is_correct": True,
                    "sources": [
                        {"image": 1},
                        {"source": "https://example.com"},
                    ],
                },
                {"text": "False", "sources": [{"image": 0}]},
            ],
        )
        response = self.upload([self.image("red"), self.image("blue")])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Alternative.objects.count(), 2)
        self.assertEqual(CorrectAnswersSources.objects.count(), 3)
        for text, color in (("True", "blue"), ("False", "red")):
            item = Alternative.objects.get(text=text)
            self.assertEqual(
                bytes(item.sources.get(image_type="image/png").image), self.image(color).read()
            )

    def test_invalid_uploads_do_not_create_a_question(self):
        for indices in ([1], [0, 0], [], [-1], ["0"]):
            self.payload["alternatives"][0]["sources"] = [{"image": i} for i in indices]
            self.assertEqual(self.upload([self.image("red")]).status_code, 400)
        self.payload["alternatives"][0]["sources"] = [{"image": 0}]
        self.assertEqual(
            self.upload([SimpleUploadedFile("invalid.png", b"invalid")]).status_code, 400
        )
        self.assertEqual(self.client.post(self.url, {"payload": "{"}).status_code, 400)
        self.assertFalse(Question.objects.exists())

    def test_invalid_nested_data_never_falls_back_to_legacy_creation(self):
        options = self.payload["alternatives"]
        for invalid in (
            [],
            options[:3],
            options + [{"text": "Extra"}],
            options[:3] + [{"text": "dns"}],
            options[:3] + [{"text": "TCP", "is_correct": True}],
            options[:3] + [{"text": "TCP", "sources": [{"source": "invalid"}]}],
        ):
            self.payload["alternatives"] = invalid
            self.assertEqual(self.submit().status_code, 400)
        self.assertFalse(Question.objects.exists())

    def test_database_failure_rolls_back_every_record(self):
        create = CorrectAnswersSources.objects.create
        with patch.object(CorrectAnswersSources.objects, "create") as mocked:

            def fail_second(**kwargs):
                if mocked.call_count == 2:
                    raise IntegrityError("simulated failure")
                return create(**kwargs)

            mocked.side_effect = fail_second
            with self.assertRaises(IntegrityError):
                self.submit()
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Alternative.objects.exists())
        self.assertFalse(CorrectAnswersSources.objects.exists())

    def test_only_author_can_edit_and_delete_pending_submission(self):
        pk = self.submit().data["id"]
        detail = reverse("my-submissions-detail", args=[pk])
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.mine).status_code, 401)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.mine).data["count"], 0)
        for method in ("get", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(detail, {}).status_code, 404)
        self.client.force_authenticate(self.author)
        self.assertEqual(self.client.patch(detail, {"text": "Updated"}).status_code, 200)
        self.assertEqual(self.client.get(detail).data["text"], "Updated")
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertFalse(CorrectAnswersSources.objects.exists())

    def test_completed_submissions_are_read_only(self):
        pk = self.submit().data["id"]
        detail = reverse("my-submissions-detail", args=[pk])
        for state in (Status.APPROVED, Status.DUPLICATE):
            Question.objects.filter(pk=pk).update(status=state)
            self.assertEqual(self.client.get(self.mine).data["count"], 1)
            self.assertEqual(self.client.get(detail).data["status"], state)
            self.assertEqual(self.client.get(reverse("my-pending-questions-list")).data["count"], 0)
            self.assertEqual(self.client.patch(detail, {"text": "Changed"}).status_code, 404)
            self.assertEqual(self.client.delete(detail).status_code, 404)

    def test_author_can_switch_correct_answer_without_losing_sources(self):
        data = self.submit().data
        first, second = data["alternatives"][:2]
        url = reverse("my-submissions-detail", args=[data["id"]])
        response = self.client.patch(
            url,
            {
                "alternatives": [
                    {"id": first["id"], "is_correct": False},
                    {"id": second["id"], "is_correct": True},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Alternative.objects.get(is_correct=True).pk, second["id"])
        self.assertEqual(
            CorrectAnswersSources.objects.filter(alternative_id=first["id"]).count(), 2
        )

    def test_edit_rejects_foreign_duplicate_and_invalid_options_atomically(self):
        data = self.submit().data
        first = data["alternatives"][0]["id"]
        other = self.submit().data["alternatives"][0]["id"]
        url = reverse("my-submissions-detail", args=[data["id"]])
        for edits in (
            [{"id": first, "is_correct": False}],
            [{"id": first, "text": "Updated"}, {"id": other, "text": "Wrong"}],
            [{"id": first, "text": "Updated"}, {"id": first, "text": "Repeated"}],
            [{"text": "Missing ID"}],
        ):
            response = self.client.patch(url, {"text": "New", "alternatives": edits}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertEqual(Question.objects.get(pk=data["id"]).text, self.payload["text"])
            self.assertEqual(Alternative.objects.get(pk=first).text, "DNS")
