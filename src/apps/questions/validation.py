from django.core.exceptions import ValidationError

from utils.enums import QuestionType


def validate_alternatives(question_type, has_answer_key, alternatives, *, complete=True):
    """Allow drafts to be assembled one alternative at a time."""
    boolean = question_type == QuestionType.TRUE_FALSE
    multiple = question_type == QuestionType.MULTIPLE_ANSWER
    size = 2 if boolean else 4
    texts = [item.text.strip().casefold() for item in alternatives]

    if len(texts) > size or (complete and len(texts) != size):
        raise ValidationError(f"Este tipo de questão exige {size} alternativas.")
    if "" in texts or len(set(texts)) != len(texts):
        raise ValidationError("As alternativas devem ser preenchidas e distintas.")
    if boolean and not set(texts).issubset({"true", "false"}):
        raise ValidationError("As alternativas devem ser True e False.")

    correct = sum(item.is_correct for item in alternatives)
    if not has_answer_key and correct:
        raise ValidationError("Uma questão sem gabarito não pode marcar respostas corretas.")
    if not multiple and correct > 1:
        raise ValidationError("Somente uma alternativa pode estar correta.")
    if complete and has_answer_key:
        if multiple and correct < 2:
            raise ValidationError("Selecione pelo menos duas alternativas corretas.")
        if not multiple and correct != 1:
            raise ValidationError("Selecione uma alternativa correta.")
