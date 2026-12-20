import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.questions.models import Question, QuestionReview
from apps.questions.reviews import transition
from apps.questions.submissions import QuestionSubmissionSerializer
from apps.users.models import User
from utils.enums import Status


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value)


def validate_batch(rows, batch):
    if not isinstance(rows, list) or not rows:
        raise CommandError("Envie uma lista JSON não vazia.")
    existing = set(Question.objects.filter(import_key__startswith=f"{batch}:")
                   .values_list("import_key", flat=True))
    seen, errors, new = set(), {}, {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not identifier(row.get("external_id")):
            raise CommandError(f"external_id inválido no item {index}.")
        key = f"{batch}:{row['external_id']}"
        if key in seen:
            raise CommandError(f"Identificador repetido: {key}")
        seen.add(key)
        if key in existing:
            continue
        if not isinstance(row.get("alternatives"), list):
            errors[key] = {"alternatives": "Informe uma lista de alternativas."}
            continue
        serializer = QuestionSubmissionSerializer(data=row)
        if serializer.is_valid():
            new[key] = serializer
        else:
            errors[key] = serializer.errors
    if errors:
        raise CommandError(json.dumps(errors, ensure_ascii=False))
    return new, len(seen & existing)


class Command(BaseCommand):
    help = "Importa um lote JSON de questões. O lote inteiro deve ser válido."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument("--batch", required=True, help="Identificador estável do lote.")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--approve-as", metavar="EMAIL", help="Aprovar novas questões como administrador.")

    def handle(self, *args, **options):
        batch = options["batch"]
        if not identifier(batch) or batch == "computing":
            raise CommandError("Lote inválido. O nome computing é reservado para a carga inicial.")
        admin = None
        if options["approve_as"] is not None:
            admin = User.objects.filter(email=options["approve_as"], is_staff=True, is_active=True).first()
            if not admin:
                raise CommandError("Informe o e-mail de um administrador ativo.")
        try:
            rows = json.loads(Path(options["file"]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CommandError(f"Erro ao ler o JSON: {exc}") from exc

        new, skipped = validate_batch(rows, batch)
        if not options["dry_run"]:
            with transaction.atomic():
                for key, serializer in new.items():
                    question = serializer.save(import_key=key, status=Status.PENDING)
                    if admin:
                        transition(pk=question.pk, actor=admin, action=QuestionReview.Action.APPROVE,
                                   feedback=f"Importação do lote {batch}")

        self.stdout.write(json.dumps({
            "batch": batch, "dry_run": options["dry_run"], "new_questions": len(new),
            "already_imported": skipped, "status": Status.APPROVED if admin else Status.PENDING,
        }))
