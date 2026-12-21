"""Server-side grading shared by study and exams. No persistence or API output."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from django.core.exceptions import ValidationError

from utils.enums import QuestionType

from .models import Question, QuestionVersion


class Outcome(StrEnum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    UNANSWERED = "unanswered"

    def points(self, weight: Decimal) -> Decimal:
        """Use the exam's configured weight, never the legacy question weight."""
        if not isinstance(weight, Decimal) or not weight.is_finite() or weight <= 0:
            raise ValueError("O peso do simulado deve ser um Decimal positivo e finito.")
        return weight if self == Outcome.CORRECT else Decimal("0")


@dataclass(frozen=True, slots=True)
class AnswerKey:
    question_type: str
    alternative_ids: frozenset[int]
    correct_ids: frozenset[int]

    @classmethod
    def from_question(cls, question: Question) -> "AnswerKey":
        items = question.eligible_alternatives()
        return cls(
            question_type=question.question_type,
            alternative_ids=frozenset(item.pk for item in items),
            correct_ids=frozenset(item.pk for item in items if item.is_correct),
        )

    @classmethod
    def from_version(cls, version: QuestionVersion) -> "AnswerKey":
        if not version.is_eligible_for_study:
            raise ValidationError("Versão indisponível para correção.", code="ineligible_question")
        items = version.content["alternatives"]
        return cls(
            question_type=version.content["question_type"],
            alternative_ids=frozenset(item["id"] for item in items),
            correct_ids=frozenset(item["id"] for item in items if item["is_correct"]),
        )

    def grade(self, selected_alternatives: list[int], *, allow_blank: bool = False) -> Outcome:
        """Grade against the captured key, independent of subsequent content edits."""
        if not isinstance(selected_alternatives, list) or any(
            type(pk) is not int or pk <= 0 for pk in selected_alternatives
        ):
            raise ValidationError(
                "Envie uma lista de IDs inteiros positivos.", code="invalid_selection"
            )
        if not selected_alternatives:
            if allow_blank:
                return Outcome.UNANSWERED
            raise ValidationError("Selecione uma alternativa.", code="empty_selection")

        selected = frozenset(selected_alternatives)
        if len(selected) != len(selected_alternatives):
            raise ValidationError("Não repita alternativas.", code="duplicate_selection")
        if not selected.issubset(self.alternative_ids):
            raise ValidationError("Alternativa fora da questão.", code="foreign_alternative")
        if self.question_type != QuestionType.MULTIPLE_ANSWER and len(selected) != 1:
            raise ValidationError("Selecione apenas uma alternativa.", code="invalid_cardinality")
        return Outcome.CORRECT if selected == self.correct_ids else Outcome.INCORRECT
