from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class QuestionFormatMigrationTests(TransactionTestCase):
    before = ("questions", "0004_rename_approved_at_question_sent_at_and_more")
    after = ("questions", "0006_enforce_question_format")

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def restore_schema(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_preserves_content_and_marks_ambiguous_records_for_review(self):
        self.addCleanup(self.restore_schema)
        apps = self.migrate(self.before)
        OldQuestion = apps.get_model("questions", "Question")
        OldAlternative = apps.get_model("questions", "Alternative")
        OldSource = apps.get_model("questions", "CorrectAnswersSources")

        def seed(texts, correct, multiple=False, known=True, status="approved"):
            row = OldQuestion.objects.create(
                text="Example",
                track="Computing",
                level="HCIA",
                status=status,
                has_answer=known,
                has_multiple_answers=multiple,
                weight=2,
            )
            for i, text in enumerate(texts):
                OldAlternative.objects.create(question=row, text=text, is_correct=i < correct)
            return row

        boolean = seed(["False", "True"], 1)
        multiple = seed("ABCD", 2, multiple=True)
        unknown = seed("ABCD", 0, known=False)
        ambiguous = seed(["Yes", "No"], 1)
        inconsistent = seed("ABCD", 0)
        rejected = seed("AB", 1, status="rejected")
        legacy = seed("ABCD", 1, status="0")
        original = OldAlternative.objects.filter(question=boolean).order_by("pk").first()
        source = OldSource.objects.create(alternative=original, source="https://example.com")

        apps = self.migrate(self.after)
        Question = apps.get_model("questions", "Question")
        Source = apps.get_model("questions", "CorrectAnswersSources")
        self.assertEqual(Question.objects.count(), 7)
        row = Question.objects.get(pk=boolean.pk)
        self.assertEqual(row.question_type, "true_false")
        self.assertEqual(row.status, "approved")
        self.assertEqual(row.track, "computing")
        self.assertEqual(row.level, "hcia")
        self.assertEqual(row.weight, 2)
        self.assertEqual(row.created_at, boolean.sent_at)
        self.assertEqual(row.updated_at, boolean.last_update)
        self.assertEqual(
            list(row.alternatives.values_list("position", "text", "is_correct")),
            [(1, "False", True), (2, "True", False)],
        )
        self.assertEqual(Source.objects.get(pk=source.pk).alternative_id, original.pk)
        self.assertEqual(Question.objects.get(pk=multiple.pk).question_type, "multiple_answer")
        single = Question.objects.get(pk=unknown.pk)
        self.assertEqual(single.question_type, "single_answer")
        self.assertFalse(single.has_answer_key)
        self.assertEqual(single.status, "approved")
        for old in (ambiguous, inconsistent, legacy):
            self.assertEqual(Question.objects.get(pk=old.pk).status, "pending")
        self.assertEqual(Question.objects.get(pk=rejected.pk).status, "rejected")

        apps = self.migrate(self.before)
        RolledBack = apps.get_model("questions", "Question")
        self.assertTrue(RolledBack.objects.get(pk=multiple.pk).has_multiple_answers)
        self.assertFalse(RolledBack.objects.get(pk=unknown.pk).has_answer)

    def test_legacy_urls_are_not_automatically_validated_or_published(self):
        self.addCleanup(self.restore_schema)
        apps = self.migrate(self.after)
        question = apps.get_model("questions", "Question").objects.create(
            text="Question",
            track="cloud",
            level="hcia",
            question_type="single_answer",
            has_answer_key=True,
            status="approved",
        )
        option = apps.get_model("questions", "Alternative").objects.create(
            question=question,
            text="A",
            is_correct=True,
        )
        old = apps.get_model("questions", "CorrectAnswersSources").objects.create(
            alternative=option,
            source="https://example.com/original",
        )
        apps = self.migrate(("questions", "0007_alternative_evidence"))
        source = apps.get_model("questions", "CorrectAnswersSources").objects.get(pk=old.pk)
        self.assertEqual(source.alternative_id, option.pk)
        self.assertEqual(source.source, old.source)
        self.assertEqual(source.status, "pending")
        self.assertIsNone(source.reviewed_by_id)
        self.assertIsNone(source.submitted_by_id)
        self.assertEqual(source.alternative.explanation, "")

    def test_legacy_review_feedback_is_preserved(self):
        self.addCleanup(self.restore_schema)
        apps = self.migrate(("questions", "0007_alternative_evidence"))
        old = apps.get_model("questions", "Question").objects.create(
            text="Question",
            track="network",
            level="hcia",
            question_type="single_answer",
            has_answer_key=False,
            status="rejected",
            feedback="Old feedback",
        )
        apps = self.migrate(("questions", "0008_question_review"))
        review = apps.get_model("questions", "QuestionReview").objects.get(question_id=old.pk)
        self.assertEqual(review.action, "legacy")
        self.assertEqual(review.feedback, "Old feedback")
        self.assertEqual(review.new_status, "rejected")
        self.assertIsNone(review.created_at)
        self.assertIsNone(review.actor_id)
