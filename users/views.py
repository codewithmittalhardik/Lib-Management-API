from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .serializers import (
    AdminSetPasswordSerializer,
    ChangePasswordSerializer,
    OAuthCompleteSerializer,
    OAuthExchangeSerializer,
    ProfileSerializer,
    RegisterSerializer,
    MyTokenSerializer,
    UserUpdateSerializer,
    ForgotPasswordSerializer,
    ResetPasswordSerializer,
    LogoutSerializer,
    UserListSerializer

)
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers as drf_serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated, IsAdminUser, AllowAny

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.conf import settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
 
from rest_framework.generics import RetrieveUpdateAPIView, RetrieveAPIView
from .models import Profile, SocialAccount
from .oauth import (
    build_suggested_username,
    exchange_oauth_code,
    sign_onboarding_payload,
)

from django.contrib.auth import authenticate
from rest_framework.authtoken.models import Token
# Create your views here.
 
User = get_user_model()

class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"message": "User registered successfully"},
            status=status.HTTP_201_CREATED
        )

class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')

        user = authenticate(
            username=username,
            password=password
        )

        if user is None:
            return Response(
                {"error": "Invalid username or password"},
                status=status.HTTP_401_UNAUTHORIZED
            )

        Token.objects.filter(user=user).delete()

        token = Token.objects.create(user=user)

        return Response({
            "message": "Login successful",
            "token": token.key,
            "username": user.username
        })

class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        return Response(
            {"message": "Logout successful"},
            status=status.HTTP_200_OK
        )

class ProfileView(RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        profile, created = Profile.objects.get_or_create(
            user=self.request.user
        )
        return profile

class ChangePasswordView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={'request': request}
        )

        serializer.is_valid(raise_exception=True)

        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        Token.objects.filter(user=user).delete()

        return Response(
            {"message": "Password changed successfully"},
            status=status.HTTP_200_OK
        )

class ForgotPasswordView(APIView):

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data['email']

        User = get_user_model()

        user = User.objects.filter(
            email__iexact=email,
            is_active=True
        ).first()

        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))

            token = PasswordResetTokenGenerator().make_token(user)

            link = (
                f"http://127.0.0.1:3000/reset-password/"
                f"?uid={uid}&token={token}"
            )

            send_mail(
                subject="Library API Password Reset",
                message=f"Use this link to reset your password: {link}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
            )

        return Response(
            {
                "message": "If an account exists with this email, "
                           "a reset link has been sent."
            },
            status=status.HTTP_200_OK
        )

class ResetPasswordView(APIView):

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data['user']
        password = serializer.validated_data['new_password']

        user.set_password(password)
        user.save()
        Token.objects.filter(user=user).delete()
        
        return Response(
            {"message": "Password reset successfully"},
            status=status.HTTP_200_OK
        )

class MyTokenView(TokenObtainPairView):
    serializer_class = MyTokenSerializer

class UserListView(ListAPIView):
    queryset = User.objects.all()
    serializer_class = UserListSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]

class UserUpdateView(RetrieveUpdateAPIView):

    queryset = User.objects.all()
    serializer_class = UserUpdateSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]

class UserDetailView(RetrieveAPIView):
    queryset = User.objects.all()
    serializer_class = UserListSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]

class AdminSetPasswordView(APIView):
    permission_classes = [IsAuthenticated, IsAdminUser]
    serializer_class = AdminSetPasswordSerializer

    def post(self, request, pk):
        target_user = get_object_or_404(User, pk=pk)
        serializer = AdminSetPasswordSerializer(
            data=request.data,
            context={'target_user': target_user}
        )
        serializer.is_valid(raise_exception=True)

        target_user.set_password(serializer.validated_data['new_password'])
        target_user.save(update_fields=['password'])
        Token.objects.filter(user=target_user).delete()

        return Response(
            {"message": "Password updated successfully"},
            status=status.HTTP_200_OK
        )


def _issue_jwt_tokens(user):
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "is_staff": user.is_staff,
    }


class OAuthLoginView(APIView):
    permission_classes = [AllowAny]
    serializer_class = OAuthExchangeSerializer

    def post(self, request, provider):
        if provider not in ("google", "github"):
            raise drf_serializers.ValidationError(
                {"provider": ["Unsupported OAuth provider."]}
            )

        serializer = OAuthExchangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        info = exchange_oauth_code(
            provider=provider,
            code=serializer.validated_data["code"],
            redirect_uri=serializer.validated_data["redirect_uri"],
        )

        social = (
            SocialAccount.objects.select_related("user")
            .filter(provider=provider, provider_uid=info["provider_uid"])
            .first()
        )
        if social:
            if not social.user.is_active:
                raise drf_serializers.ValidationError(
                    {"detail": ["This account is inactive."]}
                )
            return Response(
                {"needs_username": False, **_issue_jwt_tokens(social.user)},
                status=status.HTTP_200_OK,
            )

        existing_user = User.objects.filter(email__iexact=info["email"]).first()
        if existing_user:
            if not existing_user.is_active:
                raise drf_serializers.ValidationError(
                    {"detail": ["This account is inactive."]}
                )
            SocialAccount.objects.create(
                user=existing_user,
                provider=provider,
                provider_uid=info["provider_uid"],
                email=info["email"],
            )
            return Response(
                {"needs_username": False, **_issue_jwt_tokens(existing_user)},
                status=status.HTTP_200_OK,
            )

        onboarding_payload = {
            "provider": provider,
            "provider_uid": info["provider_uid"],
            "email": info["email"],
            "first_name": info["first_name"],
            "last_name": info["last_name"],
        }
        onboarding_token = sign_onboarding_payload(onboarding_payload)
        suggested_username = build_suggested_username(
            info["preferred_username"],
            info["email"],
        )

        return Response(
            {
                "needs_username": True,
                "onboarding_token": onboarding_token,
                "email": info["email"],
                "suggested_username": suggested_username,
                "first_name": info["first_name"],
                "last_name": info["last_name"],
                "provider": provider,
            },
            status=status.HTTP_200_OK,
        )


class OAuthCompleteView(APIView):
    permission_classes = [AllowAny]
    serializer_class = OAuthCompleteSerializer

    @transaction.atomic
    def post(self, request):
        serializer = OAuthCompleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        oauth_data = serializer.validated_data["oauth_data"]
        username = serializer.validated_data["username"]
        provider = oauth_data["provider"]
        provider_uid = oauth_data["provider_uid"]
        email = oauth_data["email"]

        if SocialAccount.objects.filter(
            provider=provider,
            provider_uid=provider_uid,
        ).exists():
            raise drf_serializers.ValidationError(
                {"detail": ["This social account is already linked. Please sign in again."]}
            )

        if User.objects.filter(email__iexact=email).exists():
            raise drf_serializers.ValidationError(
                {"email": ["An account with this email already exists. Please sign in again."]}
            )

        if User.objects.filter(username__iexact=username).exists():
            raise drf_serializers.ValidationError(
                {"username": ["A user with that username already exists."]}
            )

        user = User(
            username=username,
            email=email,
            first_name=oauth_data.get("first_name", ""),
            last_name=oauth_data.get("last_name", ""),
        )
        user.set_unusable_password()
        user.save()

        SocialAccount.objects.create(
            user=user,
            provider=provider,
            provider_uid=provider_uid,
            email=email,
        )

        return Response(_issue_jwt_tokens(user), status=status.HTTP_201_CREATED)