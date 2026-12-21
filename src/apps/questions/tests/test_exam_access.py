from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.exams.models import ExamAttempt
from apps.users.models import User


class ExamAccessTests(APITestCase):
    def test_generated_exam_blocks_indirect_solution_routes_even_for_staff(self):
        student = User.objects.create_user(email="staff@example.org", is_active=True, is_staff=True)
        self.client.force_authenticate(student)
        exam = ExamAttempt.objects.create(
            user=student,
            grade=0,
            track="cloud",
            level="hcia",
            configuration_snapshot={"version": 1},
            deadline=timezone.now() + timedelta(hours=1),
        )
        for name in [
            "questions",
            "my-submissions",
            "my-pending-questions",
            "review-questions",
            "question-reports",
            "alternatives",
            "correct-answers-sources",
            "study-question",
            "study-attempt",
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name + "-list")).status_code, 403)
                self.assertEqual(
                    self.client.get(reverse(name + "-detail", args=[1])).status_code, 403
                )
        exam.deadline = timezone.now()
        exam.save(update_fields=["deadline"])
        self.assertEqual(self.client.get(reverse("my-submissions-list")).status_code, 200)
