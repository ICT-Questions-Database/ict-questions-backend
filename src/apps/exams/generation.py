from django.db.models import Count, F
from django.db.models.fields.json import KeyTextTransform
from rest_framework.exceptions import NotFound

from apps.study.queries import study_questions
from utils.enums import QuestionType
from utils.errors import GenericError

from .models import ExamConfiguration


def _configuration(track, level):
    try:
        config = ExamConfiguration.objects.prefetch_related("rules").get(
            track=track, level=level, is_active=True
        )
    except ExamConfiguration.DoesNotExist:
        raise NotFound("Configuração indisponível.") from None
    rules = config.rules.all()
    if [r.question_type for r in rules] != QuestionType.values or sum(
        r.quantity * r.points for r in rules
    ) != 1000:
        raise GenericError(409, "Configuração de simulado inválida.", "invalid_configuration")
    return config


def _pool(config):
    return (
        study_questions()
        .alias(published_type=KeyTextTransform("question_type", "current_version__content"))
        .filter(
            track=config.track,
            level=config.level,
            current_version__content__track=config.track,
            current_version__content__level=config.level,
            published_type=F("question_type"),
        )
    )


def _availability(config, counts):
    blocks = []
    for rule in config.rules.all():
        available = counts.get(rule.question_type, 0)
        blocks.append(
            {
                "question_type": rule.question_type,
                "required": rule.quantity,
                "available": available,
                "missing": max(rule.quantity - available, 0),
            }
        )
    return {"can_start": all(b["missing"] == 0 for b in blocks), "blocks": blocks}


def exam_availability(track, level):
    config = _configuration(track, level)
    counts = _pool(config).order_by().values_list("question_type").annotate(total=Count("pk"))
    return _availability(config, dict(counts))
