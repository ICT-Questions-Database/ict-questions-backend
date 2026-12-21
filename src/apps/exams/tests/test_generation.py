from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.generation import InsufficientQuestions, generate_exam
from apps.exams.models import ExamAttempt, ExamConfiguration, ExamQuestion
from apps.questions.models import Alternative, Question
from apps.questions.versions import publish_initial_versions, publish_locked
from apps.users.models import User
from utils.enums import QuestionType
from utils.errors import GenericError


class GenerationTests(APITestCase):
    url = reverse("exam-availability")
    selection = {"track": "cloud", "level": "hcia"}

    def setUp(self):
        self.user = User.objects.create_user(email="exam@example.org", is_active=True)
        self.client.force_authenticate(self.user)

    def seed(self, counts, level="hcia", track="cloud", explained=True):
        questions = Question.objects.bulk_create(
            [
                Question(
                    text=f"Item {i}",
                    track=track,
                    level=level,
                    status="approved",
                    has_answer_key=True,
                    question_type=kind,
                )
                for kind, count in zip(QuestionType.values, counts, strict=True)
                for i in range(count)
            ]
        )
        items = []
        for q in questions:
            options = ["True", "False"] if q.question_type == "true_false" else list("ABCD")
            for position, text in enumerate(options, 1):
                items.append(
                    Alternative(
                        question=q,
                        position=position,
                        text=text,
                        is_correct=position == 1
                        or (position == 2 and q.question_type == "multiple_answer"),
                        explanation="Source",
                        explanation_at=timezone.now() if explained else None,
                    )
                )
        Alternative.objects.bulk_create(items)
        publish_initial_versions(questions, items)
        return questions

    def test_availability_requires_authentication_and_written_level(self):
        self.assertEqual(
            self.client.get(self.url, {"track": "cloud", "level": "hcie"}).status_code, 400
        )
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url, self.selection).status_code, 401)

    def test_shortage_counts_only_eligible_questions_in_selected_pool(self):
        self.seed((1, 1, 1), track="network")
        self.seed((1, 1, 1), level="hcip")
        self.seed((1, 1, 1), explained=False)
        archived = self.seed((1, 0, 0))[0]
        Question.objects.filter(pk=archived.pk).update(status="archived")
        self.seed((26, 2, 0))
        with self.assertNumQueries(3):
            response = self.client.get(self.url, self.selection)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["can_start"])
        self.assertEqual([b["missing"] for b in response.data["blocks"]], [0, 18, 15])
        self.assertEqual([b["available"] for b in response.data["blocks"]], [26, 2, 0])
        with self.assertRaises(InsufficientQuestions) as error:
            generate_exam(user=self.user, **self.selection)
        self.assertEqual(error.exception.availability, response.data)
        self.assertFalse(ExamAttempt.objects.exists())
        self.assertFalse(ExamQuestion.objects.exists())

    def test_complete_exams(self):
        for level, counts, minutes in [("hcia", (25, 20, 15), 60), ("hcip", (63, 50, 37), 120)]:
            self.seed([n + 1 for n in counts], level)
            attempt = generate_exam(user=self.user, track="cloud", level=level)
            self.assertEqual(attempt.deadline - attempt.start_date, timedelta(minutes=minutes))
            rows = list(
                ExamQuestion.objects.filter(exam_attempt=attempt)
                .select_related("question_version")
                .order_by("position")
            )
            self.assertEqual(len({row.question_id for row in rows}), sum(counts))
            self.assertEqual([row.position for row in rows], list(range(1, sum(counts) + 1)))
            self.assertEqual(sum(row.points for row in rows), Decimal("1000"))
            self.assertEqual(
                [row.question_version.content["question_type"] for row in rows],
                [
                    kind
                    for kind, count in zip(QuestionType.values, counts, strict=True)
                    for _ in range(count)
                ],
            )
            for row in rows:
                self.assertCountEqual(
                    row.alternative_order,
                    [a["id"] for a in row.question_version.content["alternatives"]],
                )
            attempt.end_date = timezone.now()
            attempt.save(update_fields=["end_date"])

    def test_preserves_snapshot_and_isolates_legacy_routes(self):
        self.seed((25, 20, 15))
        attempt = generate_exam(user=self.user, **self.selection)
        with self.assertRaises(GenericError) as error:
            generate_exam(user=self.user, **self.selection)
        self.assertEqual(error.exception.status_code, 409)
        item = ExamQuestion.objects.get(exam_attempt=attempt, position=1)
        order = item.alternative_order
        question = item.question
        question.text = "Changed"
        question.save()
        publish_locked(question)
        ExamConfiguration.objects.filter(**self.selection).update(duration_minutes=90)
        item.refresh_from_db()
        attempt.refresh_from_db()
        self.assertEqual(item.alternative_order, order)
        self.assertNotEqual(item.question_version.content["text"], question.text)
        self.assertEqual(attempt.configuration_snapshot["duration_minutes"], 60)
        self.assertEqual(
            self.client.patch(
                reverse("examattempt-finish-exam", args=[attempt.pk]), {"grade": 1000}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("examquestion-detail", args=[item.pk])).status_code, 404
        )
