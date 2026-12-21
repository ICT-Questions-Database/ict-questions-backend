from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.models import User

from .tasks import send_password_reset


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_RESET_TIMEOUT=3600,
    PASSWORD_RESET_COOLDOWN_SECONDS=60,
)
class PasswordRecoveryTests(APITestCase):
    def setUp(self):
        self.addCleanup(cache.delete, "throttle_password_recovery_127.0.0.1")
        self.user = User.objects.create_user(
            email="student@example.com", password="Old!Secret32", name="Student", is_active=True
        )
        self.request_url = reverse("forgot-password")
        self.reset_url = reverse("reset-password")
        self.password = "New!Sunset27"

    def send(self):
        send_password_reset.run(self.user.email)
        self.assertEqual(mail.outbox[-1].to, [self.user.email])
        return mail.outbox[-1].body.splitlines()[2]

    def reset(self, token, password=None, email=None):
        return self.client.post(
            self.reset_url,
            {
                "email": email or self.user.email,
                "token": token,
                "new_password": password or self.password,
            },
        )

    def login(self, password):
        return self.client.post(reverse("login"), {"email": self.user.email, "password": password})

    @patch("apps.authentication.tasks.send_password_reset.apply_async")
    def test_request_always_queues_after_commit_and_hides_account_status(self, enqueue):
        with self.captureOnCommitCallbacks(execute=True):
            known = self.client.post(self.request_url, {"email": self.user.email})
            unknown = self.client.post(self.request_url, {"email": "unknown@example.com"})
            enqueue.assert_not_called()
        self.assertEqual(known.status_code, 202)
        self.assertEqual(unknown.status_code, 202)
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(enqueue.call_count, 2)

    def test_ineligible_accounts_receive_nothing(self):
        User.objects.create_user(email="pending@example.com", password="Password123")
        User.objects.create_user(
            email="disabled@example.com", approval_status="approved", password="Password123"
        )
        User.objects.create_user(
            email="rejected@example.com", approval_status="rejected", password="Password123"
        )
        User.objects.create_user(email="unusable@example.com", is_active=True)
        for email in ("unknown", "pending", "disabled", "rejected", "unusable"):
            send_password_reset.run(f"{email}@example.com")
        self.assertEqual(mail.outbox, [])

    def test_recovery_revokes_sessions_and_only_accepts_code_once(self):
        tokens = self.login("Old!Secret32").data["tokens"]
        legacy = RefreshToken.for_user(self.user)
        profile = reverse("user_profile")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {legacy.access_token}")
        self.assertEqual(self.client.get(profile).status_code, 200)
        token = self.send()
        self.assertEqual(self.reset(token).status_code, 200)
        self.assertEqual(self.reset(token).status_code, 400)
        for access in (tokens["access"], str(legacy.access_token)):
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
            self.assertEqual(self.client.get(profile).status_code, 401)
        self.client.credentials()
        for refresh in (tokens["refresh"], str(legacy)):
            self.assertEqual(
                self.client.post(reverse("token-refresh"), {"refresh": refresh}).status_code, 401
            )
        self.assertEqual(self.login("Old!Secret32").status_code, 401)
        new = self.login(self.password).data["tokens"]
        renewed = self.client.post(reverse("token-refresh"), {"refresh": new["refresh"]})
        self.assertEqual(renewed.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {renewed.data['access']}")
        self.assertEqual(self.client.get(profile).status_code, 200)

    def test_invalid_expired_and_wrong_account(self):
        other = User.objects.create_user(
            email="other@example.com", is_active=True, password="Old!Secret32"
        )
        other_session = RefreshToken.for_user(other)
        token = self.send()
        self.assertEqual(self.reset("invalid").status_code, 400)
        self.assertEqual(self.reset(token, email=other.email).status_code, 400)
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertEqual(self.reset(token).status_code, 400)
        self.assertEqual(self.reset(token).status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {other_session.access_token}")
        self.assertEqual(self.client.get(reverse("user_profile")).status_code, 200)

    def test_password_validation_does_not_consume_code(self):
        token = self.send()
        response = self.reset(token, password="12345678")
        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)
        self.assertEqual(self.reset(token).status_code, 200)

    def test_disabled_after_delivery(self):
        token = self.send()
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertEqual(self.reset(token).status_code, 400)

    def test_cooldown_and_replacement(self):
        first = self.send()
        self.send()
        self.assertEqual(len(mail.outbox), 1)
        later = timezone.now() + timedelta(minutes=2)
        with patch("apps.authentication.tasks.timezone.now", return_value=later):
            second = self.send()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.reset(first).status_code, 400)
        self.assertEqual(self.reset(second).status_code, 200)

    @patch("apps.authentication.tasks.send_mail", side_effect=SMTPException("offline"))
    def test_failed_send_allows_retry(self, send_mail):
        with self.assertRaises(SMTPException):
            send_password_reset.run(self.user.email)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.password_reset_sent_at)

    @patch("apps.authentication.tasks.send_password_reset.apply_async")
    def test_recovery_throttle_is_shared_by_both_endpoints(self, enqueue):
        for _ in range(20):
            response = self.client.post(self.request_url, {"email": self.user.email})
            self.assertEqual(response.status_code, 202)
        self.assertEqual(self.reset("invalid").status_code, 429)
