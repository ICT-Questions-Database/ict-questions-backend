from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.models import ExamAttempt, ExamQuestion
from apps.users.models import User

from .factories import seed


class ExecutionTests(APITestCase):
    selection = {"track": "cloud", "level": "hcia"}

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="student@example.org", is_active=True)
        cls.other = User.objects.create_user(email="other@example.org", is_active=True)
        seed((25, 20, 15))

    def setUp(self):
        self.client.force_authenticate(self.user)

    def start(self):
        response = self.client.post(reverse("exam-start"), self.selection, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(set(response.data), {"id", "track", "level", "deadline", "start_date"})
        self.attempt = ExamAttempt.objects.get(pk=response.data["id"])
        self.items = reverse("exam-items", args=[self.attempt.pk])
        self.item = ExamQuestion.objects.get(exam_attempt=self.attempt, position=1)
        args = [self.attempt.pk, self.item.pk]
        self.answer = reverse("exam-answer", args=args)
        self.flag = reverse("exam-flag", args=args)
        return response.data

    def put(self, ids):
        return self.client.put(self.answer, {"selected_alternatives": ids}, format="json")

    def test_resume_and_change_answers_independently_of_flags(self):
        started = self.start()
        self.assertEqual(self.client.get(reverse("exam-current")).data, started)
        with self.assertNumQueries(2):
            rows = self.client.get(self.items).data
        self.assertEqual(len(rows), 60)
        first = rows[0]
        self.assertEqual(
            set(first),
            {
                "id",
                "position",
                "text",
                "question_type",
                "alternatives",
                "selected_alternatives",
                "flagged",
            },
        )
        for option in first["alternatives"]:
            self.assertEqual(set(option), {"id", "text"})
        a, b, *_ = self.item.alternative_order
        self.assertEqual(self.put([a]).data, {**first, "selected_alternatives": [a]})
        self.assertEqual(
            self.client.patch(self.flag, {"flagged": True}, format="json").status_code, 200
        )
        self.assertEqual(self.put([b]).status_code, 200)
        self.assertEqual(
            self.client.get(self.items).data[0],
            {**first, "selected_alternatives": [b], "flagged": True},
        )
        self.assertEqual(self.put([]).data, {**first, "flagged": True})
        self.assertEqual(
            self.client.patch(self.flag, {"flagged": False}, format="json").data, first
        )

    def test_invalid_selection_and_flag(self):
        self.start()
        a, b, *_ = self.item.alternative_order
        for ids in [[a, b], [a, a], [True], [str(a)], None, [999999999]]:
            self.assertEqual(self.put(ids).status_code, 400)
        self.assertEqual(
            self.client.patch(self.flag, {"flagged": "false"}, format="json").status_code, 400
        )
        self.item.refresh_from_db()
        self.assertEqual(self.item.selected_alternatives, [])
        self.assertFalse(self.item.flagged)

    def test_multiple_choice_partial_selection(self):
        self.start()
        item = ExamQuestion.objects.get(exam_attempt=self.attempt, position=26)
        self.answer = reverse("exam-answer", args=[self.attempt.pk, item.pk])
        self.assertEqual(self.put(self.item.alternative_order[:1]).status_code, 400)
        for n in [1, 2, 4]:
            self.assertEqual(self.put(item.alternative_order[:n]).status_code, 200)

    def test_owner_and_item_scope(self):
        self.start()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(reverse("exam-current")).status_code, 404)
        self.assertEqual(self.client.get(self.items).status_code, 404)
        self.assertEqual(self.put([]).status_code, 404)
        self.assertEqual(
            self.client.patch(self.flag, {"flagged": True}, format="json").status_code, 404
        )
        other = self.client.post(reverse("exam-start"), self.selection, format="json")
        self.answer = reverse("exam-answer", args=[other.data["id"], self.item.pk])
        self.assertEqual(self.put([]).status_code, 404)

    def test_start_validation(self):
        url = reverse("exam-start")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(url, self.selection, format="json").status_code, 401)
        self.client.force_authenticate(self.user)
        self.assertEqual(
            self.client.post(url, {**self.selection, "grade": 1000}, format="json").status_code, 400
        )
        response = self.client.post(url, {"track": "network", "level": "hcia"}, format="json")
        self.assertEqual(response.status_code, 422)
        self.assertFalse(response.data["can_start"])
        self.start()
        self.assertEqual(self.client.post(url, self.selection, format="json").status_code, 409)
        self.assertEqual(
            self.client.post(
                reverse("examattempt-start-exam"), self.selection, format="json"
            ).status_code,
            409,
        )

    def test_deadline_blocks_writes_and_releases_access(self):
        self.start()
        correct = [
            a["id"] for a in self.item.question_version.content["alternatives"] if a["is_correct"]
        ]
        self.assertEqual(self.put(correct).status_code, 200)
        now = timezone.now()
        ExamAttempt.objects.filter(pk=self.attempt.pk).update(
            deadline=now, start_date=now - timedelta(hours=1)
        )
        self.assertEqual(self.put([]).status_code, 409)
        self.assertEqual(
            self.client.patch(self.flag, {"flagged": True}, format="json").status_code, 409
        )
        self.assertEqual(self.client.get(self.items).status_code, 409)
        self.assertEqual(self.client.get(reverse("exam-current")).status_code, 404)
        self.assertEqual(self.client.get(reverse("study-question-list")).status_code, 200)
        old = self.attempt
        self.start()
        old.refresh_from_db()
        self.assertEqual(old.end_date, now)
        self.assertEqual(old.grade, 16)
