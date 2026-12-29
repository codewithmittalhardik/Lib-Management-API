from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path('login/', views.MyTokenView.as_view(), name='login'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('register/', views.RegisterView.as_view(), name='register'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('oauth/complete/', views.OAuthCompleteView.as_view(), name='oauth-complete'),
    path('oauth/<str:provider>/', views.OAuthLoginView.as_view(), name='oauth-login'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('change-password/', views.ChangePasswordView.as_view(), name='change-password'),
    path('forgot-password/', views.ForgotPasswordView.as_view(), name='forgot-password'),
    path('reset-password/', views.ResetPasswordView.as_view(), name='reset-password'),
    
    path('admin/users/', views.UserListView.as_view(), name='admin-users'),
    path('admin/users/<int:pk>/', views.UserUpdateView.as_view(), name='admin-user-detail'),
    path('admin/users/<int:pk>/details/', views.UserDetailView.as_view(), name='admin-user-details'),
    path('admin/users/<int:pk>/set-password/', views.AdminSetPasswordView.as_view(), name='admin-user-set-password'),
]