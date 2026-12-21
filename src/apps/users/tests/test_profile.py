from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.users.models import User


class ProfileTests(APITestCase):
    def setUp(self):
        self.profile_url = reverse("user_profile")
        self.user = User.objects.create_user(
            email="test@example.com",
            name="Test User",
            password="password123",
            is_active=True,
        )

    def authenticate(self):
        response = self.client.post(
            reverse("login"),
            {"email": "test@example.com", "password": "password123"},
            format="json",
        )
        token = response.data["tokens"]["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    # ---------- Leitura ----------
    def test_get_profile(self):
        self.authenticate()
        response = self.client.get(self.profile_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "test@example.com")
        self.assertEqual(response.data["name"], "Test User")

    def test_get_profile_unauthenticated(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    # ---------- Atualização ----------
    def test_update_name(self):
        self.authenticate()
        response = self.client.patch(self.profile_url, {"name": "Changed"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Changed")
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Changed")

    def test_email_is_read_only(self):
        self.authenticate()
        response = self.client.patch(
            self.profile_url, {"email": "other@example.com"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "test@example.com")

    def test_update_unauthenticated(self):
        response = self.client.patch(self.profile_url, {"name": "X"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
