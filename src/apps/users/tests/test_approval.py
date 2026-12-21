from unittest.mock import patch

from django.core import mail
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.authentication.tasks import send_verification_email
from apps.users.models import User
from apps.users.tasks import notify_account_review


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountApprovalTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email="admin@example.com", name="Admin")
        self.student = User.objects.create_user(email="student@example.com", is_active=True)
        self.pending = User.objects.create_user(
            email="pending@example.com", name="Pending", email_verified_at=timezone.now()
        )
        self.unverified = User.objects.create_user(email="unverified@example.com")
        self.queue = reverse("user-pending")
        self.rejected = reverse("user-rejected")
        self.approve = reverse("user-approve", args=[self.pending.pk])
        self.reject = reverse("user-reject", args=[self.pending.pk])
        self.client.force_authenticate(user=self.admin)

    def test_admin_only(self):
        for user, expected in ((None, 401), (self.student, 403)):
            self.client.force_authenticate(user=user)
            for url in (self.queue, self.rejected):
                self.assertEqual(self.client.get(url).status_code, expected)
            for url in (self.approve, self.reject):
                self.assertEqual(self.client.post(url).status_code, expected)

    def test_only_verified_pending_users_appear(self):
        response = self.client.get(self.queue)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(row["id"], self.pending.pk)
        self.assertNotIn("password", row)
        self.assertNotIn("verification_sent_at", row)

    def test_cannot_decide_before_confirmation(self):
        for action in ("user-approve", "user-reject"):
            result = self.client.post(reverse(action, args=[self.unverified.pk]))
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.data["detail"]["code"], "email_not_verified")

    def test_registration_to_login(self):
        self.client.force_authenticate(user=None)
        credentials = {"email": "new@example.com", "password": "Coral!Meadow83"}
        response = self.client.post(
            reverse("register"),
            {
                **credentials,
                "name": "New",
                "is_active": True,
                "approval_status": "approved",
                "is_staff": True,
                "email_verified_at": timezone.now().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email=credentials["email"])
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertIsNone(user.email_verified_at)
        send_verification_email.run(user.pk)
        token = mail.outbox[0].body.splitlines()[2]
        self.assertEqual(
            self.client.post(reverse("verify-email"), {"token": token}).status_code, 200
        )
        self.assertEqual(self.client.post(reverse("login"), credentials).status_code, 403)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(reverse("user-approve", args=[user.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["reviewed_by"], self.admin.pk)
        self.assertIsNotNone(response.data["reviewed_at"])
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(reverse("login"), credentials).status_code, 200)

    @patch("apps.users.services.notify_account_review.delay")
    def test_reversal_requires_explicit_rejected_state(self, delay):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.reject)
            self.assertEqual(response.status_code, 200)
            delay.assert_not_called()
        delay.assert_called_once_with(self.pending.pk, "rejected")
        self.assertFalse(response.data["is_active"])
        self.assertEqual(self.client.get(self.queue).data["count"], 0)
        self.assertEqual(self.client.get(self.rejected).data["results"][0]["id"], self.pending.pk)
        self.assertEqual(self.client.post(self.approve).status_code, 409)
        self.assertEqual(self.client.post(self.reject).status_code, 409)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.approve, {"expected_status": "rejected"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])
        self.assertEqual(delay.call_count, 2)
        delay.assert_called_with(self.pending.pk, "approved")
        self.assertEqual(self.client.get(self.rejected).data["count"], 0)

    def test_notifications_follow_current_decision(self):
        self.client.post(self.reject)
        notify_account_review.run(self.pending.pk, "rejected")
        self.assertIn("rejeitado", mail.outbox[0].body)
        self.client.post(self.approve, {"expected_status": "rejected"})
        notify_account_review.run(self.pending.pk, "rejected")
        notify_account_review.run(self.pending.pk, "approved")
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("aprovado", mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].to, [self.pending.email])

    def test_approval_cannot_reactivate_disabled_account(self):
        self.client.post(self.approve)
        User.objects.filter(pk=self.pending.pk).update(is_active=False)
        self.assertEqual(self.client.post(self.approve).status_code, 409)
        self.assertEqual(self.client.post(self.reject).status_code, 409)
        self.assertEqual(
            self.client.post(self.approve, {"expected_status": "approved"}).status_code, 400
        )
        self.pending.refresh_from_db()
        self.assertFalse(self.pending.is_active)

    def test_pending_account_cannot_be_activated_by_flag_alone(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.pending.pk).update(is_active=True)
