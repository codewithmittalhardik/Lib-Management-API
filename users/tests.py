import json
import shutil
import tempfile
from unittest.mock import MagicMock, patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.test import override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.authtoken.models import Token

from .models import Profile, SocialAccount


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

    def test_profile_image_can_be_cleared_and_deletes_old_file(self):
        temp_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_media, ignore_errors=True)

        gif_bytes = (
            b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
            b'\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00'
            b'\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        )
        uploaded = SimpleUploadedFile(
            'avatar.gif',
            gif_bytes,
            content_type='image/gif',
        )

        with override_settings(MEDIA_ROOT=temp_media):
            user = User.objects.create_user(
                username='photouser',
                password='Password-123',
            )
            profile = Profile.objects.create(user=user, image=uploaded)
            old_name = profile.image.name
            self.assertTrue(profile.image.storage.exists(old_name))

            self.client.force_authenticate(user=user)
            response = self.client.patch(
                '/api/users/profile/',
                {'image': None},
                format='json',
            )

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIsNone(response.data['image'])
            profile.refresh_from_db()
            self.assertFalse(profile.image)
            self.assertFalse(profile.image.storage.exists(old_name))

    def test_profile_includes_readonly_user_details_and_student_id(self):
        user = User.objects.create_user(
            username='student_jane',
            email='jane@example.com',
            first_name='Jane',
            last_name='Doe',
            password='Password-123',
        )
        self.client.force_authenticate(user=user)

        get_res = self.client.get('/api/users/profile/')
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            get_res.data['user'],
            {
                'id': user.id,
                'username': 'student_jane',
                'email': 'jane@example.com',
                'first_name': 'Jane',
                'last_name': 'Doe',
            },
        )
        self.assertEqual(get_res.data['student_id'], f'STU-{user.id:04d}')

        patch_res = self.client.patch(
            '/api/users/profile/',
            {
                'user': {'username': 'hacked', 'email': 'hacked@example.com'},
                'student_id': 'STU-9999',
                'phone': '9876543210',
            },
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.username, 'student_jane')
        self.assertEqual(patch_res.data['user']['username'], 'student_jane')
        self.assertEqual(patch_res.data['student_id'], f'STU-{user.id:04d}')
        self.assertEqual(patch_res.data['phone'], '9876543210')

    def test_profile_image_can_be_cleared_via_multipart_and_replaced(self):
        temp_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_media, ignore_errors=True)

        gif_bytes = (
            b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
            b'\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00'
            b'\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        )
        first_image = SimpleUploadedFile(
            'first.gif',
            gif_bytes,
            content_type='image/gif',
        )
        second_image = SimpleUploadedFile(
            'second.gif',
            gif_bytes,
            content_type='image/gif',
        )

        with override_settings(MEDIA_ROOT=temp_media):
            user = User.objects.create_user(
                username='multipart_user',
                password='Password-123',
            )
            profile = Profile.objects.create(user=user, image=first_image)
            first_name = profile.image.name
            self.assertTrue(profile.image.storage.exists(first_name))

            self.client.force_authenticate(user=user)

            # Replace image via multipart
            replace_res = self.client.patch(
                '/api/users/profile/',
                {'image': second_image},
                format='multipart',
            )
            self.assertEqual(replace_res.status_code, status.HTTP_200_OK)
            profile.refresh_from_db()
            second_name = profile.image.name
            self.assertNotEqual(second_name, first_name)
            self.assertFalse(profile.image.storage.exists(first_name))
            self.assertTrue(profile.image.storage.exists(second_name))

            # Clear image via multipart with empty string
            clear_res = self.client.patch(
                '/api/users/profile/',
                {'image': ''},
                format='multipart',
            )
            self.assertEqual(clear_res.status_code, status.HTTP_200_OK)
            self.assertIsNone(clear_res.data['image'])
            profile.refresh_from_db()
            self.assertFalse(profile.image)
            self.assertFalse(profile.image.storage.exists(second_name))

    def test_admin_can_set_user_password(self):
        admin_user = User.objects.create_user(
            username='admin_setter',
            password='Admin-Password-123',
            is_staff=True,
        )
        student = User.objects.create_user(
            username='student_target',
            password='Old-Password-123',
            is_staff=False,
        )

        self.client.force_authenticate(user=admin_user)
        res = self.client.post(
            f'/api/users/admin/users/{student.id}/set-password/',
            {'new_password': 'Reset-By-Admin-789'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        student.refresh_from_db()
        self.assertTrue(student.check_password('Reset-By-Admin-789'))

        mismatch = self.client.post(
            f'/api/users/admin/users/{student.id}/set-password/',
            {
                'new_password': 'Reset-By-Admin-999',
                'confirm_password': 'Different-Password-999',
            },
            format='json',
        )
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirm_password', mismatch.data['errors'])

    def test_non_staff_cannot_use_admin_set_password(self):
        student1 = User.objects.create_user(
            username='student_one',
            password='Password-123',
            is_staff=False,
        )
        student2 = User.objects.create_user(
            username='student_two',
            password='Password-456',
            is_staff=False,
        )

        res_unauth = self.client.post(
            f'/api/users/admin/users/{student2.id}/set-password/',
            {'new_password': 'Hacked-Password-999'},
            format='json',
        )
        self.assertEqual(res_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=student1)
        res_forbidden = self.client.post(
            f'/api/users/admin/users/{student2.id}/set-password/',
            {'new_password': 'Hacked-Password-999'},
            format='json',
        )
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)
        student2.refresh_from_db()
        self.assertTrue(student2.check_password('Password-456'))

    def _mock_urlopen_json(self, responses):
        side_effects = []
        for payload in responses:
            mock_resp = MagicMock()
            mock_resp.read.return_value = json.dumps(payload).encode('utf-8')
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False
            side_effects.append(mock_resp)
        return side_effects

    @override_settings(
        GOOGLE_CLIENT_ID='google-id',
        GOOGLE_CLIENT_SECRET='google-secret',
        ALLOWED_REDIRECT_ORIGINS=['http://localhost:5173'],
    )
    def test_google_oauth_onboarding_and_subsequent_login(self):
        first_responses = self._mock_urlopen_json([
            {'access_token': 'google-access-token'},
            {
                'sub': 'google-uid-123',
                'email': 'alice.reader@example.com',
                'email_verified': True,
                'given_name': 'Alice',
                'family_name': 'Reader',
            },
        ])

        with patch('users.oauth.urllib.request.urlopen', side_effect=first_responses):
            res = self.client.post(
                '/api/users/oauth/google/',
                {
                    'code': 'auth-code-123',
                    'redirect_uri': 'http://localhost:5173/oauth/callback',
                },
                format='json',
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['needs_username'])
        self.assertEqual(res.data['email'], 'alice.reader@example.com')
        self.assertEqual(res.data['first_name'], 'Alice')
        self.assertEqual(res.data['last_name'], 'Reader')
        self.assertEqual(res.data['provider'], 'google')
        self.assertTrue(res.data['suggested_username'])
        onboarding_token = res.data['onboarding_token']

        # Complete onboarding with chosen username
        complete_res = self.client.post(
            '/api/users/oauth/complete/',
            {
                'onboarding_token': onboarding_token,
                'username': '  alice_reads  ',
            },
            format='json',
        )
        self.assertEqual(complete_res.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', complete_res.data)
        self.assertIn('refresh', complete_res.data)
        self.assertFalse(complete_res.data['is_staff'])

        created_user = User.objects.get(username='alice_reads')
        self.assertFalse(created_user.has_usable_password())
        self.assertEqual(created_user.email, 'alice.reader@example.com')
        self.assertTrue(
            SocialAccount.objects.filter(
                user=created_user,
                provider='google',
                provider_uid='google-uid-123',
            ).exists()
        )

        # Second login returns tokens directly without onboarding
        second_responses = self._mock_urlopen_json([
            {'access_token': 'google-access-token-2'},
            {
                'sub': 'google-uid-123',
                'email': 'alice.reader@example.com',
                'email_verified': True,
                'given_name': 'Alice',
                'family_name': 'Reader',
            },
        ])
        with patch('users.oauth.urllib.request.urlopen', side_effect=second_responses):
            login_res = self.client.post(
                '/api/users/oauth/google/',
                {
                    'code': 'auth-code-456',
                    'redirect_uri': 'http://localhost:5173/oauth/callback',
                },
                format='json',
            )

        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertFalse(login_res.data['needs_username'])
        self.assertIn('access', login_res.data)
        self.assertIn('refresh', login_res.data)

    @override_settings(
        GITHUB_CLIENT_ID='gh-id',
        GITHUB_CLIENT_SECRET='gh-secret',
        ALLOWED_REDIRECT_ORIGINS=['http://localhost:5173'],
    )
    def test_github_oauth_links_existing_user_by_verified_email(self):
        existing = User.objects.create_user(
            username='existing_gh',
            email='DevUser@example.com',
            password='Password-123',
            is_staff=True,
        )

        gh_responses = self._mock_urlopen_json([
            {'access_token': 'gh-token'},
            {'id': 987654, 'login': 'devuser', 'name': 'Dev User'},
            [
                {'email': 'secondary@example.com', 'primary': False, 'verified': True},
                {'email': 'devuser@example.com', 'primary': True, 'verified': True},
            ],
        ])

        with patch('users.oauth.urllib.request.urlopen', side_effect=gh_responses):
            res = self.client.post(
                '/api/users/oauth/github/',
                {
                    'code': 'gh-code',
                    'redirect_uri': 'http://localhost:5173/oauth/github',
                },
                format='json',
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data['needs_username'])
        self.assertTrue(res.data['is_staff'])
        self.assertIn('access', res.data)
        self.assertTrue(
            SocialAccount.objects.filter(
                user=existing,
                provider='github',
                provider_uid='987654',
            ).exists()
        )

    @override_settings(
        GOOGLE_CLIENT_ID='google-id',
        GOOGLE_CLIENT_SECRET='google-secret',
        ALLOWED_REDIRECT_ORIGINS=['http://localhost:5173'],
    )
    def test_oauth_rejects_disallowed_redirect_uri_and_unverified_email(self):
        bad_redirect = self.client.post(
            '/api/users/oauth/google/',
            {
                'code': 'auth-code',
                'redirect_uri': 'https://evil.example.com/callback',
            },
            format='json',
        )
        self.assertEqual(bad_redirect.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('redirect_uri', bad_redirect.data['errors'])

        unverified_responses = self._mock_urlopen_json([
            {'access_token': 'google-access-token'},
            {
                'sub': 'google-unverified',
                'email': 'unverified@example.com',
                'email_verified': False,
            },
        ])
        with patch('users.oauth.urllib.request.urlopen', side_effect=unverified_responses):
            unverified_res = self.client.post(
                '/api/users/oauth/google/',
                {
                    'code': 'auth-code',
                    'redirect_uri': 'http://localhost:5173/callback',
                },
                format='json',
            )
        self.assertEqual(unverified_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', unverified_res.data['errors'])

    def test_oauth_complete_validation_errors(self):
        from users.oauth import sign_onboarding_payload

        User.objects.create_user(username='TakenUser', email='taken@example.com')

        token = sign_onboarding_payload({
            'provider': 'google',
            'provider_uid': 'uid-999',
            'email': 'fresh@example.com',
            'first_name': 'Fresh',
            'last_name': 'User',
        })

        too_short = self.client.post(
            '/api/users/oauth/complete/',
            {'onboarding_token': token, 'username': 'ab'},
            format='json',
        )
        self.assertEqual(too_short.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', too_short.data['errors'])

        duplicate = self.client.post(
            '/api/users/oauth/complete/',
            {'onboarding_token': token, 'username': 'takenuser'},
            format='json',
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', duplicate.data['errors'])

        bad_token = self.client.post(
            '/api/users/oauth/complete/',
            {'onboarding_token': 'tampered-token', 'username': 'validname'},
            format='json',
        )
        self.assertEqual(bad_token.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('onboarding_token', bad_token.data['errors'])

        existing_email_token = sign_onboarding_payload({
            'provider': 'github',
            'provider_uid': 'uid-existing-email',
            'email': 'TAKEN@example.com',
            'first_name': 'Dup',
            'last_name': 'Email',
        })
        dup_email_res = self.client.post(
            '/api/users/oauth/complete/',
            {'onboarding_token': existing_email_token, 'username': 'brand_new_user'},
            format='json',
        )
        self.assertEqual(dup_email_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', dup_email_res.data['errors'])
