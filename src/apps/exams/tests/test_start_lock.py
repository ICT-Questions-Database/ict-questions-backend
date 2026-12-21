from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.urls import reverse
from rest_framework.test import APIClient, APITransactionTestCase

from apps.exams.models import ExamAttempt, ExamConfiguration
from apps.users.models import User
from utils.enums import QuestionType

from .factories import seed


class ConcurrentStartTests(APITransactionTestCase):
    def test_legacy_and_generated_start_share_the_same_lock(self):
        user = User.objects.create_user(email="race@example.org", is_active=True)
        selection = {"track": "cloud", "level": "hcia"}
        config, created = ExamConfiguration.objects.get_or_create(
            **selection, is_active=True, defaults={"duration_minutes": 60, "passing_score": 600}
        )
        if created:
            for kind, quantity, points in zip(
                QuestionType.values, [25, 20, 15], [16, 18, 16], strict=True
            ):
                config.rules.create(question_type=kind, quantity=quantity, points=points)
        seed((25, 20, 15))
        barrier = Barrier(2, timeout=10)

        def start(name):
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait()
                return client.post(reverse(name), selection, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            codes = list(workers.map(start, ["exam-start", "examattempt-start-exam"]))
        self.assertIn(codes, [[201, 409], [409, 200]])
        self.assertEqual(ExamAttempt.objects.filter(user=user, end_date__isnull=True).count(), 1)
