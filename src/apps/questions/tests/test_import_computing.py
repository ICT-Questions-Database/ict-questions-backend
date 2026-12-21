import json
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.questions.management.commands.import_computing import prepare
from apps.questions.models import Alternative, CorrectAnswersSources, Question


class ComputingImportTests(TestCase):
    def run_import(self, **kwargs):
        output = StringIO()
        call_command("import_computing", stdout=output, **kwargs)
        return json.loads(output.getvalue())

    def test_fixture_preview(self):
        report = self.run_import(dry_run=True)
        self.assertFalse(Question.objects.exists())
        self.assertEqual(report["total"], 697)
        self.assertEqual(report["new_questions"], 645)
        self.assertEqual(len(report["rejected"]), 52)
        self.assertEqual(report["missing_markings"], [50, 56, 130, 183, 246])
        self.assertEqual(report["repeated_text"], [[1, 551], [22, 473]])
        self.assertEqual(report["repeated_source_ids"], {"690": 5})
        self.assertEqual(len(report["invalid_sources"]), 377)
        self.assertEqual(
            report["types"], {"single_answer": 490, "multiple_answer": 4, "true_false": 151}
        )

    def test_import_preserves_links_and_review_on_rerun(self):
        original = Question.objects.create(
            text="Existing",
            track="network",
            level="hcia",
            question_type="single_answer",
            has_answer_key=False,
            status="approved",
        )
        self.run_import()
        self.assertEqual(
            Question.objects.filter(import_key__isnull=False, status="approved").count(), 645
        )
        self.assertEqual(
            Question.objects.filter(
                import_key__isnull=False, status="approved", has_answer_key=False
            ).count(),
            2,
        )
        self.assertEqual(Alternative.objects.count(), 2278)
        self.assertEqual(CorrectAnswersSources.objects.filter(status="pending").count(), 305)
        first = Question.objects.get(import_key="computing:1")
        self.assertEqual(first.reviews.get().new_status, "approved")
        self.assertEqual(first.versions.get().version, 1)
        self.assertFalse(first.is_eligible_for_study())
        self.assertEqual(first.created_at.isoformat(), "2025-10-13T11:42:39+00:00")
        self.assertEqual(first.track, "computing")
        self.assertEqual(first.level, "hcia")
        self.assertEqual(first.alternatives.get(position=1).text, "openssh")
        self.assertEqual(
            first.alternatives.get(position=2).sources.get().source,
            "https://support.huaweicloud.com/hcs-introduction/index.html",
        )
        first.status = "rejected"
        first.save()
        self.assertEqual(self.run_import()["new_questions"], 0)
        first.refresh_from_db()
        original.refresh_from_db()
        self.assertEqual(original.text, "Existing")
        self.assertEqual(first.status, "rejected")
        self.assertEqual(Question.objects.count(), 646)
        self.assertEqual(CorrectAnswersSources.objects.count(), 305)

    def test_failure_rolls_back(self):
        with patch.object(CorrectAnswersSources.objects, "bulk_create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.run_import()
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Alternative.objects.exists())

    def test_unknown_key_and_conflicting_marking_are_distinct(self):
        rows = [
            {
                "model": "questions.Question",
                "pk": 1,
                "fields": {
                    "text": "TCP?",
                    "level": "HCIA",
                    "track": "Computing",
                    "weight": "1.00",
                    "has_answer": False,
                    "has_multiple_answers": False,
                    "approved_at": "2025-10-13T11:42:39Z",
                    "last_update": "2025-10-16T12:28:34Z",
                },
            }
        ]
        for pk, text in enumerate(["True", "False"], 1):
            rows.append(
                {
                    "model": "questions.Alternative",
                    "pk": pk,
                    "fields": {"question": 1, "text": text, "is_correct": False},
                }
            )
        report = prepare(rows, set())[0]
        self.assertEqual(report["without_key"], [1])
        self.assertEqual(report["new_questions"], 1)
        rows[-1]["fields"]["is_correct"] = True
        self.assertIn(1, prepare(rows, set())[0]["rejected"])
        with self.assertRaises(CommandError):
            prepare(rows + [rows[0]], set())
