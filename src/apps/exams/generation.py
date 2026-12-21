from collections import defaultdict
from datetime import timedelta
from random import shuffle

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Window
from django.db.models.fields.json import KeyTextTransform
from rest_framework.exceptions import NotFound

from apps.study.queries import study_questions
from utils.enums import QuestionType
from utils.errors import GenericError

from .models import ExamAttempt, ExamConfiguration, ExamQuestion
from .serializers import ExamConfigurationSerializer


class InsufficientQuestions(Exception):
    def __init__(self, availability):
        self.availability = availability
        super().__init__("Questões insuficientes para gerar o simulado.")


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


@transaction.atomic
def generate_exam(*, user, track, level):
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    if ExamAttempt.objects.filter(
        user=user, configuration_snapshot__isnull=False, end_date__isnull=True
    ).exists():
        raise GenericError(409, "Já existe um simulado em andamento.", "active_exam")
    config = _configuration(track, level)
    pool = _pool(config)
    # One SQL statement keeps all three random samples on the same database snapshot.
    blocks = [
        pool.filter(question_type=rule.question_type)
        .annotate(available=Window(expression=Count("pk")))
        .order_by("?")[: rule.quantity]
        for rule in config.rules.all()
    ]
    selected = defaultdict(list)
    counts = {}
    for question in blocks[0].union(*blocks[1:], all=True):
        selected[question.question_type].append(question)
        counts[question.question_type] = question.available
    availability = _availability(config, counts)
    if not availability["can_start"]:
        raise InsufficientQuestions(availability)

    items = []
    for rule in config.rules.all():
        questions = selected[rule.question_type]
        shuffle(questions)
        for question in questions:
            version = question.current_version
            order = [item["id"] for item in version.content["alternatives"]]
            shuffle(order)
            items.append(
                ExamQuestion(
                    question=question,
                    question_version=version,
                    position=len(items) + 1,
                    alternative_order=order,
                    points=rule.points,
                )
            )
    attempt = ExamAttempt.objects.create(
        user=user,
        track=track,
        level=level,
        grade=0,
        configuration_snapshot=dict(ExamConfigurationSerializer(config).data),
    )
    attempt.deadline = attempt.start_date + timedelta(minutes=config.duration_minutes)
    attempt.save(update_fields=["deadline"])
    for item in items:
        item.exam_attempt = attempt
    ExamQuestion.objects.bulk_create(items)
    return attempt
