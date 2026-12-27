from django.core import mail
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.authtoken.models import Token

from .models import Profile


class UserAPITest(APITestCase):
    def test_register_login_and_profile(self):
        register = self.client.post(
            '/api/users/register/',
            {
                'username': 'newuser',
                'email': 'new@example.com',
                'password': 'strong-pass-123',
            },
            format='json',
        )
        self.assertEqual(register.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(username='newuser').exists())

        login = self.client.post(
            '/api/users/login/',
            {'username': 'newuser', 'password': 'strong-pass-123'},
            format='json',
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn('token', login.data)

        user = User.objects.get(username='newuser')
        self.client.force_authenticate(user=user)

        profile = self.client.get('/api/users/profile/')
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data['user'], user.id)

        updated = self.client.patch(
            '/api/users/profile/',
            {
                'phone': '1234567890',
                'address': 'Library Street',
                'date_of_birth': '2000-01-15',
            },
            format='json',
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data['phone'], '1234567890')
        self.assertEqual(updated.data['address'], 'Library Street')
        self.assertEqual(Profile.objects.get(user=user).address, 'Library Street')

    def test_register_rejects_duplicate_username(self):
        User.objects.create_user(username='existing', password='pass12345')

        response = self.client.post(
            '/api/users/register/',
            {
                'username': 'existing',
                'email': 'existing@example.com',
                'password': 'strong-pass-123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data['errors'])

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(
            '/api/users/login/',
            {'username': 'missing', 'password': 'wrong'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn('error', response.data)

    def test_profile_requires_authentication(self):
        response = self.client.get('/api/users/profile/')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_change_password_and_reject_invalid_new_password(self):
        user = User.objects.create_user(
            username='passworduser',
            password='Original-Password-123',
        )
        self.client.force_authenticate(user=user)

        invalid = self.client.post(
            '/api/users/change-password/',
            {
                'old_password': 'Original-Password-123',
                'new_password': 'password',
                'confirm_password': 'password',
            },
            format='json',
        )
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('new_password', invalid.data['errors'])

        changed = self.client.post(
            '/api/users/change-password/',
            {
                'old_password': 'Original-Password-123',
                'new_password': 'Better-Password-456',
                'confirm_password': 'Better-Password-456',
            },
            format='json',
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password('Better-Password-456'))

    def test_logout_revokes_token(self):
        user = User.objects.create_user(username='logoutuser')
        token = Token.objects.create(user=user)
        self.client.force_authenticate(user=user)

        response = self.client.post('/api/users/logout/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(Token.objects.filter(key=token.key).exists())

    def test_forgot_password_sends_reset_link_only_for_existing_email(self):
        user = User.objects.create_user(
            username='resetuser',
            email='reset@example.com',
        )

        response = self.client.post(
            '/api/users/forgot-password/',
            {'email': user.email},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('uid=', mail.outbox[0].body)

        unknown = self.client.post(
            '/api/users/forgot-password/',
            {'email': 'unknown@example.com'},
            format='json',
        )
        self.assertEqual(unknown.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

    def test_reset_password_changes_password(self):
        user = User.objects.create_user(username='resetuser')
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = PasswordResetTokenGenerator().make_token(user)

        response = self.client.post(
            '/api/users/reset-password/',
            {
                'uid': uid,
                'token': token,
                'new_password': 'Fresh-Password-987',
                'confirm_password': 'Fresh-Password-987',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password('Fresh-Password-987'))
