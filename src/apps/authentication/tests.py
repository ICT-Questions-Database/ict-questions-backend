from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.db import transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.users.models import User

from .tasks import schedule_verification, send_verification_email


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_VERIFICATION_COOLDOWN_SECONDS=60,
    EMAIL_VERIFICATION_TTL_SECONDS=86400,
)
class EmailVerificationTests(APITestCase):
    def setUp(self):
        self.email = "pending@example.com"
        self.user = User.objects.create_user(email=self.email, name="Pending")
        self.verify = reverse("verify-email")
        self.resend = reverse("resend-verification")

    def send(self):
        send_verification_email.run(self.user.pk)
        self.assertEqual(mail.outbox[-1].to, [self.email])
        return mail.outbox[-1].body.splitlines()[2]

    def confirm(self, token):
        return self.client.post(self.verify, {"token": token}, format="json")

    @patch("apps.authentication.tasks.send_verification_email.delay")
    def test_registration_enqueues_after_commit(self, delay):
        data = {"name": "New", "email": "new@example.com", "password": "Coral!Meadow83"}
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("register"), data)
            self.assertEqual(response.status_code, 201)
            delay.assert_not_called()
        delay.assert_called_once_with(response.data["data"]["id"])

    @patch("apps.authentication.tasks.send_verification_email.delay")
    def test_rollback_never_sends_email(self, delay):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                schedule_verification(self.user.pk)
                transaction.set_rollback(True)
        delay.assert_not_called()

    def test_confirmation_is_single_use_and_does_not_activate(self):
        token = self.send()
        self.assertEqual(self.confirm(token).status_code, 200)
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.email_verified_at)
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.confirm(token).status_code, 400)
        send_verification_email.run(self.user.pk)
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_or_expired_token(self):
        token = self.send()
        for value in ("invalid", token + "x", ""):
            self.assertEqual(self.confirm(value).status_code, 400)
        with self.settings(EMAIL_VERIFICATION_TTL_SECONDS=-1):
            response = self.confirm(token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"]["code"], "invalid_verification_token")
        self.user.refresh_from_db()
        self.assertIsNone(self.user.email_verified_at)

    def test_token_is_bound_to_email(self):
        token = self.send()
        self.user.email = "changed@example.com"
        self.user.save(update_fields=["email"])
        self.assertEqual(self.confirm(token).status_code, 400)

    def test_cooldown_and_replacement(self):
        first = self.send()
        send_verification_email.run(self.user.pk)
        self.assertEqual(len(mail.outbox), 1)
        with patch(
            "apps.authentication.tasks.timezone.now",
            return_value=timezone.now() + timedelta(minutes=2),
        ):
            second = self.send()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.confirm(first).status_code, 400)
        self.assertEqual(self.confirm(second).status_code, 200)

    @patch("apps.authentication.tasks.send_verification_email.delay")
    def test_resend_only_schedules_pending_accounts(self, delay):
        User.objects.create_user(email="active@example.com", is_active=True)
        User.objects.create_user(email="verified@example.com", email_verified_at=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            responses = [
                self.client.post(self.resend, {"email": email})
                for email in (
                    self.email,
                    "missing@example.com",
                    "active@example.com",
                    "verified@example.com",
                )
            ]
        for response in responses:
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.data, responses[0].data)
        delay.assert_called_once_with(self.user.pk)

    @patch("apps.authentication.tasks.send_mail", side_effect=SMTPException("offline"))
    def test_failed_delivery_releases_reservation(self, send_mail):
        with self.assertRaises(SMTPException):
            send_verification_email.run(self.user.pk)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.verification_sent_at)

    @patch("apps.authentication.tasks.send_verification_email.delay")
    def test_resend_during_cooldown_does_not_queue(self, delay):
        self.send()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.resend, {"email": self.email})
        self.assertEqual(response.status_code, 202)
        delay.assert_not_called()

    @patch("apps.authentication.tasks.send_verification_email.delay", side_effect=OSError)
    def test_broker_failure_preserves_registration_for_resend(self, delay):
        data = {"name": "New", "email": "new@example.com", "password": "Coral!Meadow83"}
        with self.assertLogs("django", level="ERROR"):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("register"), data)
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email=data["email"])
        self.assertIsNone(user.verification_sent_at)
        self.assertFalse(user.is_active)
