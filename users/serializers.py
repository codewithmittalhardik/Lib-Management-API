from rest_framework import serializers
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.http import urlsafe_base64_decode
from .models import Profile
from .oauth import unsign_onboarding_token, validate_redirect_uri

User = get_user_model()

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password']
    
    def create(self, data):
        user = User.objects.create_user(
            username=data['username'],
            email=data['email'],
            password=data['password']
        )
        return user

class ProfileUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
        ]
        read_only_fields = fields


class ProfileSerializer(serializers.ModelSerializer):
    user = ProfileUserSerializer(read_only=True)
    student_id = serializers.SerializerMethodField()
    image = serializers.ImageField(allow_null=True, required=False)

    class Meta:
        model = Profile
        fields = [
            'id',
            'user',
            'student_id',
            'phone',
            'address',
            'date_of_birth',
            'image'
        ]

        read_only_fields = ['id', 'user', 'student_id']

    def get_student_id(self, obj):
        return f"STU-{obj.user_id:04d}"

    def update(self, instance, validated_data):
        if 'image' in validated_data:
            new_image = validated_data.get('image')
            old_image = instance.image
            if old_image and (new_image is None or new_image != old_image):
                old_image.delete(save=False)

        return super().update(instance, validated_data)

class ChangePasswordSerializer(serializers.Serializer):

    old_password = serializers.CharField(
        required=True,
        write_only=True
    )

    new_password = serializers.CharField(
        required=True,
        write_only=True
    )

    confirm_password = serializers.CharField(
        required=True,
        write_only=True
    )

    def validate(self, data):
        user = self.context['request'].user

        if not user.check_password(data['old_password']):
            raise serializers.ValidationError(
                {"old_password": "Old password is incorrect"}
            )

        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match"}
            )

        if len(data['new_password']) < 8:
            raise serializers.ValidationError(
                {"new_password": "Password must have at least 8 characters"}
            )

        if data['old_password'] == data['new_password']:
            raise serializers.ValidationError(
                {"new_password": "New password must be different"}
            )

        try:
            validate_password(data['new_password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {'new_password': list(exc.messages)}
            )

        return data

class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()

class ResetPasswordSerializer(serializers.Serializer):

    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate(self, data):
        User = get_user_model()

        try:
            uid = urlsafe_base64_decode(data['uid']).decode()
            user = User.objects.get(pk=uid)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            raise serializers.ValidationError(
                {"error": "Invalid reset link"}
            )

        token = data['token']

        if not PasswordResetTokenGenerator().check_token(user, token):
            raise serializers.ValidationError(
                {"error": "Invalid or expired reset link"}
            )

        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError(
                {"error": "Passwords do not match"}
            )

        try:
            validate_password(data['new_password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {'new_password': list(exc.messages)}
            )

        data['user'] = user

        return data

class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def validate(self, data):
        try:
            token = RefreshToken(data['refresh'])
            token.blacklist()
        except Exception:
            raise serializers.ValidationError(
                {"error": "Invalid refresh token"}
            )

        return data

class MyTokenSerializer(TokenObtainPairSerializer):

    def validate(self, attrs):
        data = super().validate(attrs)

        data["is_staff"] = self.user.is_staff

        return data

class UserListSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'is_staff',
            'is_active'
        ]

class UserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'is_staff',
            'is_active'
        ]

class AdminSetPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(required=True, write_only=True)
    confirm_password = serializers.CharField(required=False, write_only=True)

    def validate(self, data):
        confirm = data.get('confirm_password')
        if confirm is not None and data['new_password'] != confirm:
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match"}
            )

        target_user = self.context.get('target_user')
        try:
            validate_password(data['new_password'], target_user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {'new_password': list(exc.messages)}
            )

        return data


class OAuthExchangeSerializer(serializers.Serializer):
    code = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)
    redirect_uri = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)

    def validate_redirect_uri(self, value):
        return validate_redirect_uri(value)


class OAuthCompleteSerializer(serializers.Serializer):
    onboarding_token = serializers.CharField(required=True, allow_blank=False)
    username = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)

    def validate_username(self, value):
        username = value.strip()
        if len(username) < 3:
            raise serializers.ValidationError(
                "Username must be at least 3 characters long."
            )
        if len(username) > 150:
            raise serializers.ValidationError(
                "Username must be 150 characters or fewer."
            )

        validator = UnicodeUsernameValidator()
        try:
            validator(username)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))

        if User.objects.filter(username__iexact=username).exists():
            raise serializers.ValidationError(
                "A user with that username already exists."
            )

        return username

    def validate(self, data):
        oauth_data = unsign_onboarding_token(data['onboarding_token'])
        required_keys = ('provider', 'provider_uid', 'email')
        if not isinstance(oauth_data, dict) or not all(oauth_data.get(k) for k in required_keys):
            raise serializers.ValidationError(
                {"onboarding_token": ["Invalid onboarding token payload."]}
            )
        data['oauth_data'] = oauth_data
        return data