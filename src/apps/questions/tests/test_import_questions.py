import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command, CommandError
from django.test import TestCase

from apps.questions.models import Question
from apps.users.models import User


class BatchTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "questions.json"
        self.row = {
            "external_id": "1", "track": "network", "level": "hcip", "text": "TCP?",
            "question_type": "true_false", "has_answer_key": True, "status": "approved",
            "alternatives": [
                {"text": "True", "is_correct": True, "sources": [{"source": "https://example.org"}]},
                {"text": "False"},
            ],
        }

    def load(self, *rows, batch="network-1", **options):
        self.file.write_text(json.dumps(rows))
        out = StringIO()
        call_command("import_questions", str(self.file), batch=batch, stdout=out, **options)
        return json.loads(out.getvalue())

    def test_preview_isolation_and_approval(self):
        admin = User.objects.create_superuser(email="admin@example.org")
        self.assertEqual(self.load(self.row, dry_run=True)["new_questions"], 1)
        self.assertFalse(Question.objects.exists())
        self.load(self.row)
        self.assertEqual(self.load(self.row, approve_as=admin.email)["already_imported"], 1)
        self.assertEqual(Question.objects.get().status, "pending")
        self.load(dict(self.row, track="cloud"), batch="cloud", approve_as=admin.email)
        question = Question.objects.get(import_key="cloud:1")
        self.assertEqual(question.status, "approved")
        self.assertEqual(question.reviews.get().actor, admin)
        self.assertEqual(question.alternatives.get(is_correct=True).sources.get().status, "pending")

    def test_invalid_batch_cannot_write(self):
        student = User.objects.create_user(email="user@example.org", is_active=True)
        with self.assertRaises(CommandError):
            self.load(self.row, approve_as=student.email)
        with self.assertRaises(CommandError):
            self.load(self.row, batch="computing")
        for row in (self.row, dict(self.row, external_id="2", alternatives=[]),
                    dict(self.row, external_id="2", track="invalid")):
            with self.assertRaises(CommandError):
                self.load(self.row, row)
        self.assertFalse(Question.objects.exists())
