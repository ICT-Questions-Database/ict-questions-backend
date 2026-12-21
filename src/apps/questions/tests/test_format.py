from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.questions.models import Alternative, Question
from apps.questions.validation import validate_alternatives
from apps.users.models import User
from utils.enums import QuestionType, Status


class FormatTests(SimpleTestCase):
    def options(self, texts, correct):
        return [Alternative(text=text, is_correct=i < correct) for i, text in enumerate(texts)]

    def test_cardinality_and_answer_key_matrix(self):
        for kind, texts, valid_counts in (
            (QuestionType.SINGLE_ANSWER, "ABCD", {1}),
            (QuestionType.MULTIPLE_ANSWER, "ABCD", {2, 3, 4}),
            (QuestionType.TRUE_FALSE, ["True", "False"], {1}),
        ):
            for count in range(len(texts) + 1):
                for has_key in (True, False):
                    with self.subTest(kind=kind, count=count, has_key=has_key):
                        options = self.options(texts, count)
                        if count in (valid_counts if has_key else {0}):
                            validate_alternatives(kind, has_key, options)
                        else:
                            with self.assertRaises(ValidationError):
                                validate_alternatives(kind, has_key, options)

    def test_invalid_choices(self):
        for kind, texts in (
            (QuestionType.TRUE_FALSE, ["Yes", "No"]),
            (QuestionType.TRUE_FALSE, ["False"]),
            (QuestionType.SINGLE_ANSWER, ["A", "B", "C", " a "]),
            (QuestionType.SINGLE_ANSWER, ["A", "B", "C", " "]),
            (QuestionType.MULTIPLE_ANSWER, "ABC"),
            (QuestionType.SINGLE_ANSWER, "ABCDE"),
        ):
            with self.subTest(kind=kind, texts=texts), self.assertRaises(ValidationError):
                validate_alternatives(kind, False, self.options(texts, 0))


class QuestionFormatAPITests(APITestCase):
    def setUp(self):
        user = User.objects.create_user(email="student@example.com", is_active=True)
        self.client.force_authenticate(user=user)
        self.url = reverse("questions-list")
        self.payload = {"text": "Example", "level": "hcia", "track": "cloud"}

    def test_boolean_options_and_unknown_key(self):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "question_type": "true_false",
                "has_answer_key": False,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        options = response.data["alternatives"]
        self.assertEqual([(x["position"], x["text"]) for x in options], [(1, "True"), (2, "False")])
        detail = reverse("alternatives-detail", args=[options[0]["id"]])
        self.assertEqual(self.client.patch(detail, {"text": "Yes"}).status_code, 400)
        self.assertEqual(self.client.patch(detail, {"is_correct": True}).status_code, 400)
        self.assertFalse(Alternative.objects.filter(is_correct=True).exists())

    def test_legacy_input_and_response(self):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "has_answer": True,
                "has_multiple_answers": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["question_type"], "multiple_answer")
        self.assertTrue(response.data["has_answer_key"])
        self.assertTrue(response.data["has_multiple_answers"])
        self.assertTrue(response.data["has_answer"])

    def test_format_and_key_filters(self):
        for kind in QuestionType.values:
            Question.objects.create(
                **self.payload,
                question_type=kind,
                status=Status.APPROVED,
                has_answer_key=kind != QuestionType.TRUE_FALSE,
            )
        response = self.client.get(
            self.url, {"question_type": ["single_answer", "multiple_answer"]}
        )
        self.assertEqual(response.data["count"], 2)
        for field in ("has_answer", "has_answer_key"):
            response = self.client.get(self.url, {field: "false"})
            self.assertEqual(response.data["count"], 1)
            self.assertEqual(response.data["results"][0]["question_type"], "true_false")

    def test_reject_invalid_type_and_weight(self):
        for changes in ({"question_type": "unknown"}, {"weight": 0}, {"weight": -1}):
            payload = {
                **self.payload,
                "question_type": "single_answer",
                "has_answer_key": True,
                **changes,
            }
            self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
