from decimal import Decimal
from itertools import combinations

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.questions.grading import AnswerKey, Outcome
from apps.questions.models import Question
from utils.enums import QuestionType, Status


class GradingTests(TestCase):
    def question(self, kind=QuestionType.SINGLE_ANSWER, correct=(1,)):
        question = Question.objects.create(
            track="cloud",
            level="hcia",
            text="Question",
            question_type=kind,
            has_answer_key=True,
            status=Status.APPROVED,
        )
        texts = ["False", "True"] if kind == QuestionType.TRUE_FALSE else list("ABCD")
        ids = []
        for position, text in enumerate(texts, 1):
            item = question.alternatives.create(
                text=text,
                position=position,
                is_correct=position in correct,
                explanation="Published" if position in correct else "",
                explanation_at=timezone.now() if position in correct else None,
            )
            ids.append(item.pk)
        return question, ids

    def test_single_and_boolean_require_one_selection(self):
        for kind in (QuestionType.SINGLE_ANSWER, QuestionType.TRUE_FALSE):
            question, ids = self.question(kind)
            key = AnswerKey.from_question(question)
            self.assertEqual(key.grade([ids[0]]), Outcome.CORRECT)
            self.assertEqual(key.grade([ids[1]]), Outcome.INCORRECT)
            with self.assertRaises(ValidationError):
                key.grade(ids[:2], allow_blank=True)

    def test_multiple_requires_exact_set_in_any_order(self):
        for count in (2, 3, 4):
            question, ids = self.question(QuestionType.MULTIPLE_ANSWER, range(1, count + 1))
            key = AnswerKey.from_question(question)
            for size in range(1, 5):
                for selected in combinations(ids, size):
                    expected = (
                        Outcome.CORRECT if list(selected) == ids[:count] else Outcome.INCORRECT
                    )
                    self.assertEqual(key.grade(list(reversed(selected))), expected)

    def test_invalid_selections_do_not_count_as_wrong_answers(self):
        question, ids = self.question(QuestionType.MULTIPLE_ANSWER, (1, 2))
        _, others = self.question()
        key = AnswerKey.from_question(question)
        for data in (
            None,
            "1",
            {},
            1,
            [True],
            [0],
            [-1],
            [1.0],
            ["1"],
            [[]],
            [ids[0], ids[0]],
            [ids[0], others[0]],
        ):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                key.grade(data, allow_blank=True)

    def test_blank_requires_explicit_exam_handling(self):
        question, _ = self.question()
        key = AnswerKey.from_question(question)
        with self.assertRaises(ValidationError):
            key.grade([])
        self.assertEqual(key.grade([], allow_blank=True), Outcome.UNANSWERED)

    def test_ineligible_questions_cannot_produce_keys(self):
        question, _ = self.question()
        for state in Status.values:
            if state != Status.APPROVED:
                question.status = state
                with self.assertRaises(ValidationError):
                    AnswerKey.from_question(question)
        question.status = Status.APPROVED
        question.has_answer_key = False
        with self.assertRaises(ValidationError):
            AnswerKey.from_question(question)
        question.has_answer_key = True
        question.alternatives.update(explanation_at=None)
        with self.assertRaises(ValidationError):
            AnswerKey.from_question(question)
        invalid, _ = self.question(QuestionType.MULTIPLE_ANSWER, (1,))
        with self.assertRaises(ValidationError):
            AnswerKey.from_question(invalid)

    def test_key_survives_edits_and_grading_needs_no_database(self):
        question, ids = self.question()
        question = Question.objects.prefetch_related("alternatives").get(pk=question.pk)
        with self.assertNumQueries(0):
            key = AnswerKey.from_question(question)
        question.alternatives.update(is_correct=False)
        with self.assertNumQueries(0):
            self.assertEqual(key.grade([ids[0]]), Outcome.CORRECT)
            self.assertEqual(key.grade([ids[1]]), Outcome.INCORRECT)

    def test_exam_awards_full_decimal_weight_or_zero(self):
        for weight in map(Decimal, ("16", "18", "6.4", "7.2")):
            self.assertEqual(Outcome.CORRECT.points(weight), weight)
            self.assertEqual(Outcome.INCORRECT.points(weight), Decimal("0"))
            self.assertEqual(Outcome.UNANSWERED.points(weight), Decimal("0"))
        for invalid in (6.4, Decimal("-1"), Decimal("0"), Decimal("NaN"), Decimal("Infinity")):
            with self.assertRaises(ValueError):
                Outcome.CORRECT.points(invalid)
