from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.exams.models import ExamConfiguration


class ExamConfigurationTests(APITestCase):
    url = reverse("examconfiguration-list")

    def setUp(self):
        self.client.force_authenticate(get_user_model()(pk=1))

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_active_configurations_and_ordered_rules(self):
        ExamConfiguration.objects.create(
            track="cloud", level="hcia", version=2, duration_minutes=60, passing_score=600
        )
        with self.assertNumQueries(2):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [(c["track"], c["level"]) for c in response.data],
            [
                (track, level)
                for track in ("cloud", "network", "computing")
                for level in ("hcia", "hcip")
            ],
        )
        for config in response.data:
            hcia = config["level"] == "hcia"
            self.assertEqual(config["version"], 1)
            self.assertEqual(config["duration_minutes"], 60 if hcia else 120)
            self.assertEqual(Decimal(config["passing_score"]), 600)
            rules = config["rules"]
            self.assertEqual(
                [r["question_type"] for r in rules],
                ["single_answer", "multiple_answer", "true_false"],
            )
            self.assertEqual([r["quantity"] for r in rules], [25, 20, 15] if hcia else [63, 50, 37])
            self.assertEqual(
                [r["points"] for r in rules],
                ["16.00", "18.00", "16.00"] if hcia else ["6.40", "7.20", "6.40"],
            )
            self.assertEqual(sum(r["quantity"] * Decimal(r["points"]) for r in rules), 1000)

    def test_rejects_invalid_configurations(self):
        for level, version, active in [("hcie", 1, True), ("hcia", 2, True), ("hcia", 1, False)]:
            with (
                self.subTest(level=level, version=version),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                ExamConfiguration.objects.create(
                    track="cloud",
                    level=level,
                    version=version,
                    is_active=active,
                    duration_minutes=60,
                    passing_score=600,
                )

    def test_rejects_duplicate_rule(self):
        config = ExamConfiguration.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            config.rules.create(question_type="single_answer", quantity=1, points=1)
