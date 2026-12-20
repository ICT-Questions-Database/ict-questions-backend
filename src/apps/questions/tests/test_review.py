from django.urls import reverse
from rest_framework.test import APITestCase

from apps.questions.models import CorrectAnswersSources, Question, QuestionReview
from apps.users.models import User
from utils.enums import Status


class QuestionReviewTests(APITestCase):
    def setUp(self):
        self.author = User.objects.create_user(email="author@example.com", is_active=True)
        self.admin = User.objects.create_superuser(email="admin@example.com")
        self.other = User.objects.create_user(email="other@example.com", is_active=True)
        self.client.force_authenticate(self.author)
        self.payload = {
            "text": "Is TCP connection-oriented?", "track": "network", "level": "hcia",
            "question_type": "true_false", "has_answer_key": True,
            "alternatives": [
                {"text": "True", "is_correct": True, "sources": [{"source": "https://example.org"}]},
                {"text": "False"},
            ],
        }
        self.bank = reverse("questions-list")
        response = self.client.post(self.bank, self.payload, format="json")
        self.pk = response.data["id"]
        self.question = Question.objects.get(pk=self.pk)
        self.review = reverse("review-questions-detail", args=[self.pk])
        self.mine = reverse("my-submissions-detail", args=[self.pk])
        self.client.force_authenticate(self.admin)

    def decide(self, action, **data):
        return self.client.post(f"{self.review}{action}/", data, format="json")

    def test_queue_to_published_question(self):
        queue = reverse("review-questions-list")
        self.assertEqual(self.client.get(queue).data["count"], 1)
        detail = self.client.get(self.review)
        self.assertEqual(detail.data["submitted_by"], self.author.pk)
        self.assertEqual(detail.data["alternatives"][0]["sources"][0]["source"], "https://example.org")
        result = self.decide("approve", feedback="OK")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["status"], "approved")
        self.assertEqual(result.data["reviewed_by"], self.admin.pk)
        self.assertIsNotNone(result.data["reviewed_at"])
        self.assertEqual(self.client.get(queue).data["count"], 0)
        self.assertEqual(self.decide("reject", feedback="Late").status_code, 409)
        self.assertEqual(self.question.reviews.count(), 1)
        self.client.force_authenticate(self.other)
        row = self.client.get(self.bank).data["results"][0]
        for field in ("submitted_by", "reviewed_by", "feedback", "reviews"):
            self.assertNotIn(field, row)
        self.assertNotIn("sources", row["alternatives"][0])
        self.question.refresh_from_db()
        self.assertFalse(self.question.is_eligible_for_study())

    def test_approved_without_key_only_available_for_consultation(self):
        self.question.alternatives.update(is_correct=False)
        self.assertEqual(self.decide("approve").status_code, 400)
        self.assertFalse(self.question.reviews.exists())
        self.question.has_answer_key = False
        self.question.save()
        self.assertEqual(self.decide("approve").status_code, 200)
        self.question.refresh_from_db()
        self.assertFalse(self.question.is_eligible_for_study())

    def test_rejection_requires_feedback_and_allows_correction(self):
        for feedback in ("", "   "):
            self.assertEqual(self.decide("reject", feedback=feedback).status_code, 400)
        self.assertEqual(self.decide("reject").status_code, 400)
        self.assertEqual(self.decide("reject", feedback="Fix wording").status_code, 200)
        self.client.force_authenticate(self.author)
        self.assertEqual(self.client.delete(self.mine).status_code, 404)
        self.assertEqual(self.client.patch(self.mine, {"text": "Updated"}).status_code, 200)
        source = CorrectAnswersSources.objects.get()
        url = reverse("correct-answers-sources-detail", args=[source.pk])
        self.assertEqual(self.client.patch(url, {"source": "https://new.example.com"}).status_code, 200)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 200)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 409)
        self.question.refresh_from_db()
        self.assertEqual(self.question.status, Status.PENDING)
        self.assertIsNone(self.question.reviewed_by)
        self.assertIsNone(self.question.reviewed_at)
        history = self.client.get(self.mine + "history/").data
        self.assertEqual([entry["action"] for entry in history], ["reject", "resubmit"])
        self.assertEqual(history[0]["feedback"], "Fix wording")
        self.assertNotIn("actor", history[0])
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.decide("approve").status_code, 200)
        history = self.client.get(self.review + "history/").data
        self.assertEqual([entry["actor"] for entry in history], [self.admin.pk, self.author.pk, self.admin.pk])

    def test_request_changes_and_invalid_resubmission(self):
        result = self.decide("request-changes", feedback="Check answer")
        self.assertEqual(result.data["status"], "changes_requested")
        self.client.force_authenticate(self.author)
        url = reverse("alternatives-detail", args=[self.question.alternatives.first().pk])
        self.assertEqual(self.client.patch(url, {"is_correct": False}).status_code, 200)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 400)
        self.assertEqual(self.question.reviews.count(), 1)
        self.assertEqual(self.client.patch(url, {"is_correct": True}).status_code, 200)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 200)

    def test_duplicate_requires_approved_reference(self):
        self.assertEqual(self.decide("mark-duplicate", duplicate_of=self.pk).status_code, 400)
        reference = self.client.post(self.bank, self.payload, format="json").data["id"]
        self.assertEqual(self.decide("mark-duplicate", duplicate_of=reference).status_code, 400)
        approve = reverse("review-questions-approve", args=[reference])
        self.assertEqual(self.client.post(approve).status_code, 200)
        self.assertEqual(self.decide("mark-duplicate", duplicate_of=reference).status_code, 200)
        event = self.question.reviews.get()
        self.assertEqual(event.duplicate_of_id, reference)
        self.assertEqual(event.new_status, Status.DUPLICATE)
        self.client.force_authenticate(self.author)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 409)

    def test_decisions_and_history_are_private(self):
        for user, expected in ((None, 401), (self.author, 403), (self.other, 403)):
            self.client.force_authenticate(user)
            for action in ("approve", "reject", "mark-duplicate", "request-changes"):
                self.assertEqual(self.decide(action).status_code, expected)
            self.assertEqual(self.client.get(self.review + "history/").status_code, expected)
        self.assertEqual(self.client.get(self.mine + "history/").status_code, 404)
        self.assertEqual(self.client.post(self.mine + "resubmit/").status_code, 404)
        self.assertFalse(QuestionReview.objects.exists())

    def test_staff_edits_are_audited_and_do_not_approve(self):
        response = self.client.patch(self.review, {"text": "Updated"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], Status.PENDING)
        event = self.question.reviews.get()
        self.assertEqual(event.action, "edit")
        self.assertEqual(event.changed_fields, "text")
        self.assertEqual(event.actor, self.admin)
        self.assertEqual(self.decide("approve").status_code, 200)
        self.assertEqual(self.client.patch(self.review, {"text": "Corrected"}).status_code, 200)
        self.assertEqual(self.question.reviews.last().new_status, Status.APPROVED)

    def test_review_update_cannot_replace_decision(self):
        result = self.client.patch(self.review, {"status": "approved"})
        self.assertEqual(result.status_code, 400)
        self.question.refresh_from_db()
        self.assertEqual(self.question.status, Status.PENDING)
        self.assertFalse(self.question.reviews.exists())

    def test_admin_can_approve_own_submission_only_by_explicit_action(self):
        result = self.client.post(self.bank, self.payload, format="json")
        self.assertEqual(result.data["status"], Status.PENDING)
        approve = reverse("review-questions-approve", args=[result.data["id"]])
        self.assertEqual(self.client.post(approve).status_code, 200)
        question = Question.objects.get(pk=result.data["id"])
        self.assertEqual(question.submitted_by, self.admin)
        self.assertEqual(question.reviewed_by, self.admin)
