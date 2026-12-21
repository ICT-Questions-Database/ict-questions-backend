from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.questions.models import Question
from apps.users.models import User
from utils.enums import Level, QuestionType, Track


class ConsultationTests(APITestCase):
    def setUp(self):
        self.student = User.objects.create_user(email="student@example.org", is_active=True)
        self.other = User.objects.create_user(email="other@example.org", is_active=True)
        self.client.force_authenticate(self.student)
        self.url = reverse("questions-list")
        self.question = self.create_question()
        self.detail = reverse("questions-detail", args=[self.question.pk])
        self.first = self.question.alternatives.create(
            position=1,
            text="Linux kernel",
            is_correct=True,
            explanation="Published",
            explanation_at=timezone.now(),
        )
        self.first.sources.create(source="https://example.org/private")
        self.question.alternatives.create(
            position=2, text="Linux shell", is_correct=False, explanation="Draft"
        )
        for position, text in enumerate(["Windows", "Other"], 3):
            self.question.alternatives.create(position=position, text=text, is_correct=False)

    def create_question(
        self, text="Operating systems", track="computing", level="hcia", status="approved"
    ):
        return Question.objects.create(
            text=text,
            status=status,
            track=track,
            level=level,
            question_type="single_answer",
            has_answer_key=True,
            submitted_by=self.other,
            reviewed_by=self.other,
        )

    def test_metadata_requires_login(self):
        url = reverse("questions-metadata")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_authenticate(self.student)
        self.assertEqual(
            self.client.get(url).data,
            {
                "tracks": Track.values,
                "levels": Level.values,
                "question_types": QuestionType.values,
            },
        )

    def test_search_and_pagination(self):
        second = self.create_question("Linux services", "cloud", "hcip")
        self.create_question("Linux routing", "network")
        self.create_question("Linux storage", "cloud", "hcie")
        pending = self.create_question("Linux draft", status="pending")
        params = {
            "search": "LINUX",
            "track": ["computing", "cloud"],
            "level": ["hcia", "hcip"],
            "question_type": ["single_answer", "true_false"],
            "page_size": 1,
        }
        for page, expected in enumerate([self.question, second], 1):
            result = self.client.get(self.url, dict(params, page=page)).data
            self.assertEqual(result["count"], 2)
            self.assertEqual(result["results"][0]["id"], expected.pk)
        self.assertEqual(self.client.get(self.url, {"track": "invalid"}).status_code, 400)
        self.assertEqual(
            self.client.get(reverse("questions-detail", args=[pending.pk])).status_code, 404
        )
        self.assertEqual(self.client.get(self.url, {"search": "Published"}).data["count"], 0)

    def test_published_content_only_and_unknown_answer(self):
        detail = self.client.get(self.detail).data
        self.assertEqual(self.client.get(self.url).data["results"][0], detail)
        for field in ("submitted_by", "reviewed_by", "reviewed_at", "import_key"):
            self.assertNotIn(field, detail)
        first, second = detail["alternatives"][:2]
        self.assertTrue(first["is_correct"])
        self.assertFalse(second["is_correct"])
        self.assertEqual(first["explanation"], "Published")
        self.assertEqual(second["explanation"], "")
        self.assertNotIn("sources", first)
        self.assertNotIn("explanation_by", first)
        self.question.has_answer_key = False
        self.question.save()
        detail = self.client.get(self.detail).data
        self.assertFalse(detail["has_answer_key"])
        self.assertTrue(all(item["is_correct"] is None for item in detail["alternatives"]))

    def test_active_exam_is_scoped_to_owner(self):
        response = self.client.post(
            reverse("examattempt-start-exam"),
            {
                "track": "network",
                "level": "hcia",
                "user": self.other.pk,
            },
        )
        self.assertEqual(response.data["user"], self.student.pk)
        finish = reverse("examattempt-finish-exam", args=[response.data["id"]])
        for url in (self.url, self.detail):
            self.assertEqual(self.client.get(url).status_code, 403)
            self.client.force_authenticate(self.other)
            self.assertEqual(self.client.get(url).status_code, 200)
            self.client.force_authenticate(self.student)
        self.assertEqual(self.client.patch(finish, {}).status_code, 200)
        self.assertEqual(self.client.get(self.detail).status_code, 200)
