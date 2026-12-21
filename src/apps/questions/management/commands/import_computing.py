import json
from collections import Counter, defaultdict
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.dateparse import parse_datetime

from apps.questions.models import Alternative, CorrectAnswersSources, Question, QuestionReview
from apps.questions.validation import validate_alternatives
from apps.questions.versions import publish_initial_versions
from utils.enums import Level, QuestionType, Status, Track

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "computing_questions.json"


def index_fixture(rows):
    questions, alternatives, sources = {}, {}, []
    tables = {
        "questions.Question": questions,
        "questions.Alternative": alternatives,
    }
    for row in rows:
        if row["model"] == "questions.CorrectAnswersSources":
            sources.append((row["pk"], row["fields"]))
            continue
        table = tables[row["model"]]
        pk = row["pk"]
        if pk in table:
            raise CommandError(f"ID repetido em {row['model']}: {pk}")
        table[pk] = row["fields"]

    options = {pk: [] for pk in questions}
    evidence = {pk: [] for pk in alternatives}
    for pk, item in sorted(alternatives.items()):
        options[item["question"]].append((pk, item))
    for pk, source in sources:
        evidence[source["alternative"]].append((pk, source["source"]))
    return questions, options, evidence, Counter(pk for pk, _ in sources)


def prepare(rows, existing):
    questions, options, evidence, source_ids = index_fixture(rows)
    duplicates = defaultdict(list)
    rejected, missing, unknown, invalid_sources = {}, [], [], []
    accepted, alternatives, sources, dates = [], [], [], []
    for pk, fields in questions.items():
        text = fields["text"].strip()
        duplicates[text.casefold()].append(pk)
        items, urls = [], []
        for position, (item_id, item) in enumerate(options[pk], 1):
            if type(item["is_correct"]) is not bool:
                raise CommandError(f"Marcação inválida na alternativa {item_id}")
            option = Alternative(
                text=item["text"].strip(), position=position, is_correct=item["is_correct"]
            )
            items.append(option)
            for source_id, value in evidence[item_id]:
                source = CorrectAnswersSources(alternative=option, source=value.strip())
                try:
                    if not source.source:
                        raise ValidationError("Fonte vazia.")
                    source._meta.get_field("source").clean(source.source, source)
                except ValidationError:
                    invalid_sources.append(
                        {"question": pk, "alternative": item_id, "source": source_id}
                    )
                else:
                    urls.append(source)

        multiple = fields["has_multiple_answers"]
        declared = fields["has_answer"]
        if type(multiple) is not bool or type(declared) is not bool:
            raise CommandError(f"Indicadores inválidos na questão {pk}")
        kind = QuestionType.SINGLE_ANSWER
        if multiple:
            kind = QuestionType.MULTIPLE_ANSWER
        elif sorted(item.text.casefold() for item in items) == ["false", "true"]:
            kind = QuestionType.TRUE_FALSE

        marked = any(item.is_correct for item in items)
        if declared and not marked:
            missing.append(pk)
        elif not declared and not marked:
            unknown.append(pk)
        question = Question(
            import_key=f"computing:{pk}",
            status=Status.APPROVED,
            text=text,
            track=fields["track"].strip().lower(),
            level=fields["level"].strip().lower(),
            weight=fields["weight"],
            question_type=kind,
            has_answer_key=declared and marked,
        )
        try:
            if float(question.weight) <= 0:
                raise ValidationError("Peso inválido.")
            if question.track != Track.COMPUTING or question.level not in Level.values:
                raise ValidationError("Track ou nível inválido.")
            question.full_clean(
                exclude=["submitted_by", "reviewed_by"],
                validate_unique=False,
                validate_constraints=False,
            )
            validate_alternatives(kind, question.has_answer_key, items)
        except ValidationError as error:
            rejected[pk] = error.messages
            continue
        if question.import_key in existing:
            continue
        created = parse_datetime(fields["approved_at"])
        updated = parse_datetime(fields["last_update"])
        if not created or not updated or updated < created:
            raise CommandError(f"Datas inválidas na questão {pk}")
        dates.append((created, updated))
        accepted.append(question)
        for item in items:
            item.question = question
        alternatives.extend(items)
        sources.extend(urls)

    report = {
        "total": len(questions),
        "already_imported": sum(f"computing:{pk}" in existing for pk in questions),
        "new_questions": len(accepted),
        "new_alternatives": len(alternatives),
        "new_sources": len(sources),
        "types": Counter(q.question_type for q in accepted),
        "rejected": rejected,
        "missing_markings": missing,
        "without_key": unknown,
        "repeated_text": [ids for ids in duplicates.values() if len(ids) > 1],
        "invalid_sources": invalid_sources,
        "repeated_source_ids": {pk: count for pk, count in source_ids.items() if count > 1},
    }
    return report, accepted, alternatives, sources, dates


class Command(BaseCommand):
    help = "Importa a fixture legada de Computing aprovada para consulta. Emite relatório JSON."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Validar sem escrever no banco.")

    def handle(self, *args, **options):
        existing = set(
            Question.objects.filter(import_key__startswith="computing:").values_list(
                "import_key", flat=True
            )
        )
        try:
            rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
            report, questions, items, sources, dates = prepare(rows, existing)
        except (KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
            raise CommandError(f"Fixture inválida ou referência ausente: {exc}") from exc
        if not options["dry_run"] and questions:
            with transaction.atomic():
                Question.objects.bulk_create(questions)
                # auto_now e auto_now_add são preenchidos durante o INSERT.
                for question, (created, updated) in zip(questions, dates, strict=True):
                    question.created_at, question.updated_at = created, updated
                Question.objects.bulk_update(
                    questions, ["created_at", "updated_at"], batch_size=200
                )
                QuestionReview.objects.bulk_create(
                    [
                        QuestionReview(
                            question=q,
                            action=QuestionReview.Action.LEGACY,
                            new_status=Status.APPROVED,
                            feedback="Carga inicial de Computing",
                        )
                        for q in questions
                    ]
                )
                Alternative.objects.bulk_create(items)
                publish_initial_versions(questions, items)
                CorrectAnswersSources.objects.bulk_create(sources)
        report["status"] = Status.APPROVED
        report["dry_run"] = options["dry_run"]
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
