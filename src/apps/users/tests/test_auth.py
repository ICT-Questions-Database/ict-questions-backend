from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.users.models import User


class AuthTests(APITestCase):
    def setUp(self):
        self.register_url = reverse("register")
        self.login_url = reverse("login")
        self.logout_url = reverse("logout")
        self.refresh_url = reverse("token-refresh")

        # usuário ativo pré-existente para os fluxos de login
        self.user = User.objects.create_user(
            email="test@example.com",
            name="Test User",
            password="password123",
            is_active=True,
        )

    def _login(self, email="test@example.com", password="password123"):
        return self.client.post(
            self.login_url,
            {"email": email, "password": password},
            format="json",
        )

    # ---------- Register ----------
    def test_register_success_creates_inactive_user(self):
        data = {"email": "new@example.com", "name": "New", "password": "Coral!Meadow83"}
        response = self.client.post(self.register_url, data, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_active)

    def test_register_missing_fields(self):
        response = self.client.post(self.register_url, {"email": "x@example.com"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_duplicate_email(self):
        data = {"email": "test@example.com", "name": "Dup", "password": "Coral!Meadow83"}
        response = self.client.post(self.register_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # ---------- Login ----------
    def test_login_success_returns_tokens(self):
        response = self._login()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data["tokens"])
        self.assertIn("refresh", response.data["tokens"])

    def test_login_invalid_password(self):
        response = self._login(password="wrongpass")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["detail"]["code"], "invalid_credentials")

    def test_login_nonexistent_user(self):
        response = self._login(email="ghost@example.com", password="irrelevant")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["detail"]["code"], "invalid_credentials")

    def test_login_inactive_account(self):
        User.objects.create_user(
            email="inactive@example.com",
            name="Inactive",
            password="password123",
            is_active=False,
        )
        response = self._login(email="inactive@example.com", password="password123")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["detail"]["code"], "account_inactive")

    def test_login_missing_fields(self):
        response = self.client.post(self.login_url, {"email": ""}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # ---------- Refresh ----------
    def test_refresh_token_success(self):
        refresh = self._login().data["tokens"]["refresh"]

        response = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_refresh_token_invalid(self):
        response = self.client.post(self.refresh_url, {"refresh": "invalid"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_missing(self):
        response = self.client.post(self.refresh_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # ---------- Logout ----------
    def test_logout_blacklists_refresh_token(self):
        login = self._login()
        access = login.data["tokens"]["access"]
        refresh = login.data["tokens"]["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.post(self.logout_url, {"refresh_token": refresh}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # após o logout o refresh vai para a blacklist e deixa de ser aceito
        self.client.credentials()
        refreshed = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(refreshed.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_requires_authentication(self):
        refresh = self._login().data["tokens"]["refresh"]

        response = self.client.post(self.logout_url, {"refresh_token": refresh}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_invalid_token(self):
        access = self._login().data["tokens"]["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.post(
            self.logout_url, {"refresh_token": "not-a-token"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout_rejects_token_from_another_user(self):
        # refresh token pertence ao self.user
        victim_refresh = self._login().data["tokens"]["refresh"]

        # outro usuário autenticado tenta invalidar o token da vítima
        User.objects.create_user(
            email="attacker@example.com",
            name="Attacker",
            password="password123",
            is_active=True,
        )
        attacker_access = self._login(email="attacker@example.com", password="password123").data[
            "tokens"
        ]["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {attacker_access}")
        response = self.client.post(
            self.logout_url, {"refresh_token": victim_refresh}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["detail"]["code"], "token_owner_mismatch")

    def test_registration_uses_configured_password_policy(self):
        for password in ("12345678", "nocapitals!458", "NoSymbols456"):
            response = self.client.post(
                self.register_url,
                {
                    "name": "New",
                    "email": "new@example.org",
                    "password": password,
                },
            )
            self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email="new@example.org").exists())

    def test_invalid_password_queries_account_once(self):
        from django.contrib.auth import authenticate

        with self.assertNumQueries(1):
            self.assertIsNone(authenticate(username=self.user.email, password="wrong"))
