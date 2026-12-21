from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.questions.models import Alternative, Question
from apps.questions.versions import publish_initial_versions
from apps.users.models import User
from utils.enums import QuestionType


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
