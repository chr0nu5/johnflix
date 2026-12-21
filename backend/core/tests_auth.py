"""
Authentication Tests
Tests for user authentication, login, and token management.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from .test_mixins import CacheTestMixin


class AuthenticationTestCase(CacheTestMixin, TestCase):
    """Test suite for authentication endpoints"""

    def setUp(self):
        """Set up test client and test user"""
        self.client = APIClient()
        self.login_url = reverse("auth_login")
        self.refresh_url = reverse("auth_refresh")

        # Create test user
        self.username = "testuser"
        self.password = "testpass123"
        self.user = User.objects.create_user(
            username=self.username,
            password=self.password,
            email="test@example.com",
            first_name="Test",
            last_name="User",
        )

    def test_create_user(self):
        """Test that user was created successfully"""
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(self.user.username, self.username)
        self.assertEqual(self.user.email, "test@example.com")
        self.assertEqual(self.user.first_name, "Test")
        self.assertEqual(self.user.last_name, "User")
        self.assertTrue(self.user.check_password(self.password))

    def test_login_success(self):
        """Test successful login with valid credentials"""
        response = self.client.post(
            self.login_url, {"username": self.username, "password": self.password}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        # Verify tokens are not empty
        self.assertTrue(len(response.data["access"]) > 0)
        self.assertTrue(len(response.data["refresh"]) > 0)

    def test_login_invalid_credentials(self):
        """Test login fails with invalid credentials"""
        response = self.client.post(
            self.login_url, {"username": self.username, "password": "wrongpassword"}
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)

    def test_login_missing_username(self):
        """Test login fails when username is missing"""
        response = self.client.post(self.login_url, {"password": self.password})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_missing_password(self):
        """Test login fails when password is missing"""
        response = self.client.post(self.login_url, {"username": self.username})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_nonexistent_user(self):
        """Test login fails for non-existent user"""
        response = self.client.post(
            self.login_url, {"username": "nonexistent", "password": "password"}
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_refresh_success(self):
        """Test token refresh with valid refresh token"""
        # First, login to get tokens
        login_response = self.client.post(
            self.login_url, {"username": self.username, "password": self.password}
        )
        refresh_token = login_response.data["refresh"]

        # Use refresh token to get new access token
        refresh_response = self.client.post(
            self.refresh_url, {"refresh": refresh_token}
        )

        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh_response.data)
        self.assertTrue(len(refresh_response.data["access"]) > 0)

    def test_token_refresh_invalid_token(self):
        """Test token refresh fails with invalid token"""
        response = self.client.post(self.refresh_url, {"refresh": "invalid_token"})

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_refresh_missing_token(self):
        """Test token refresh fails when token is missing"""
        response = self.client.post(self.refresh_url, {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_authenticated_request(self):
        """Test making authenticated request with access token"""
        # Login to get access token
        login_response = self.client.post(
            self.login_url, {"username": self.username, "password": self.password}
        )
        access_token = login_response.data["access"]

        # Make authenticated request to profile endpoint
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        profile_response = self.client.get(reverse("profile"))

        self.assertEqual(profile_response.status_code, status.HTTP_200_OK)
        self.assertEqual(profile_response.data["username"], self.username)

    def test_unauthenticated_request(self):
        """Test that protected endpoints require authentication"""
        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_multiple_users(self):
        """Test creating and authenticating multiple users"""
        # Create second user
        user2 = User.objects.create_user(
            username="testuser2",
            password="testpass456",
            email="test2@example.com",
        )

        self.assertEqual(User.objects.count(), 2)

        # Test login for both users
        response1 = self.client.post(
            self.login_url, {"username": self.username, "password": self.password}
        )
        response2 = self.client.post(
            self.login_url, {"username": "testuser2", "password": "testpass456"}
        )

        self.assertEqual(response1.status_code, status.HTTP_200_OK)
        self.assertEqual(response2.status_code, status.HTTP_200_OK)

        # Tokens should be different
        self.assertNotEqual(response1.data["access"], response2.data["access"])

    def test_user_properties(self):
        """Test user model properties and methods"""
        # Test is_active
        self.assertTrue(self.user.is_active)

        # Test is_staff
        self.assertFalse(self.user.is_staff)

        # Test is_superuser
        self.assertFalse(self.user.is_superuser)

        # Test get_full_name
        self.assertEqual(self.user.get_full_name(), "Test User")

        # Test get_short_name
        self.assertEqual(self.user.get_short_name(), "Test")

    def test_superuser_creation(self):
        """Test creating a superuser"""
        admin = User.objects.create_superuser(
            username="admin", password="admin123", email="admin@example.com"
        )

        self.assertTrue(admin.is_active)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

        # Test login as superuser
        response = self.client.post(
            self.login_url, {"username": "admin", "password": "admin123"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
