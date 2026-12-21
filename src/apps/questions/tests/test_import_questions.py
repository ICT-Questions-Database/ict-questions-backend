import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.questions.models import Question
from apps.users.models import User


class BatchTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "questions.json"
        self.row = {
            "external_id": "1",
            "track": "network",
            "level": "hcip",
            "text": "TCP?",
            "question_type": "true_false",
            "has_answer_key": True,
            "status": "approved",
            "alternatives": [
                {
                    "text": "True",
                    "is_correct": True,
                    "sources": [{"source": "https://example.org"}],
                },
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
        for row in (
            self.row,
            dict(self.row, external_id="2", alternatives=[]),
            dict(self.row, external_id="2", track="invalid"),
        ):
            with self.assertRaises(CommandError):
                self.load(self.row, row)
        self.assertFalse(Question.objects.exists())

    def test_bulk_approval_preserves_sources_versions_and_audit(self):
        admin = User.objects.create_superuser(email="bulk@example.org")
        rows = [dict(self.row, external_id=str(i), text=f"Question {i}") for i in range(100)]
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            result = self.load(*rows, approve_as=admin.email)
        self.assertEqual(result["new_questions"], 100)
        self.assertLessEqual(sum(q["sql"].startswith("SELECT") for q in queries), 2)
        for q in Question.objects.select_related("current_version").prefetch_related(
            "reviews", "alternatives__sources"
        ):
            self.assertEqual(q.current_version.question_id, q.pk)
            self.assertFalse(q.current_version.is_eligible_for_study)
            self.assertEqual(q.current_version.content["text"], q.text)
            self.assertEqual(
                q.current_version.content["alternatives"][0]["id"], q.alternatives.all()[0].pk
            )
            self.assertEqual(q.reviews.all()[0].actor_id, admin.pk)
            self.assertEqual(q.alternatives.all()[0].sources.all()[0].status, "pending")
        self.assertEqual(self.load(*rows, approve_as=admin.email)["new_questions"], 0)

    def test_approval_failure_rolls_back_entire_batch(self):
        from unittest.mock import patch

        from apps.questions.models import QuestionReview, QuestionVersion

        admin = User.objects.create_superuser(email="rollback@example.org")
        with patch.object(QuestionReview.objects, "bulk_create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.load(self.row, approve_as=admin.email)
        self.assertFalse(Question.objects.exists())
        self.assertFalse(QuestionVersion.objects.exists())
