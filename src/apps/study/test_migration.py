from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase



class VersionMigrationTests(TransactionTestCase):
    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def restore(self):
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_shared_snapshots_round_trip(self):
        self.addCleanup(self.restore)
        old = [("users", "0004_password_recovery"), ("study", "0001_initial"), ("questions", "0011_archive_submissions")]
        apps = self.migrate(old)
        question = apps.get_model("questions", "Question").objects.create(
            text="Current", track="cloud", level="hcia", status="approved",
            question_type="true_false", has_answer_key=True,
        )
        student = apps.get_model("users", "User").objects.create(email="history@example.org")
        attempts = apps.get_model("study", "StudyAttempt").objects
        originals = [{"text": "First"}, {"text": "First"}, {"text": "Second"}]
        for index, content in enumerate(originals):
            attempts.create(
                question_id=question.pk, user_id=student.pk, snapshot=content,
                selected_alternatives=[index + 1], is_correct=index == 1,
            )
        apps = self.migrate([("study", "0004_use_versions")])
        rows = apps.get_model("study", "StudyAttempt").objects.order_by("pk")
        self.assertEqual([row.question_version.version for row in rows], [1, 1, 2])
        self.assertEqual([row.question_version.content for row in rows], originals)
        self.assertEqual([row.is_correct for row in rows], [False, True, False])
        versions = apps.get_model("questions", "QuestionVersion").objects
        self.assertEqual(versions.get(version=3).content["text"], "Current")
        apps = self.migrate(old)
        restored = apps.get_model("study", "StudyAttempt").objects.order_by("pk")
        self.assertEqual([row.snapshot for row in restored], originals)
        self.assertEqual([row.selected_alternatives for row in restored], [[1], [2], [3]])
