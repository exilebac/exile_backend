from django.urls import path
from .views import (
    RegisterView, ProfileView, CustomLoginView, ResetPasswordView,
    ForgotPasswordView, ConfirmPasswordResetView,
    ChangePasswordView, ChangeEmailView, ConfirmChangeEmailView,
    LogoutView, DeleteAccountView, ActiveSessionsView,
    RevokeSessionView, NotificationPreferencesView, TestSendEmailView,
    SetupTwoFactorView, ConfirmTwoFactorView, DisableTwoFactorView,
    VerifyTwoFactorLoginView, ResendTwoFactorOtpView, BugReportView,
    GoogleAuthView, CompleteProfileView
)
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

urlpatterns = [
    path('register/', RegisterView.as_view(), name='register'),
    path('google/', GoogleAuthView.as_view(), name='google_auth'),
    path('auth/google/', GoogleAuthView.as_view(), name='google_auth_alias'),
    path('complete-profile/', CompleteProfileView.as_view(), name='complete_profile'),
    path('verify-profile/', CompleteProfileView.as_view(), name='verify_profile'),
    path('login/', CustomLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('forgot-password/', ForgotPasswordView.as_view(), name='forgot_password'),
    path('reset-password/', ResetPasswordView.as_view(), name='reset_password'),
    path('reset-password/confirm/', ConfirmPasswordResetView.as_view(), name='confirm_reset_password'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('profile/', ProfileView.as_view(), name='profile'),
    path('me/', ProfileView.as_view(), name='me'),
    path('change-password/', ChangePasswordView.as_view(), name='change_password'),
    path('change-email/', ChangeEmailView.as_view(), name='change_email'),
    path('change-email/confirm/', ConfirmChangeEmailView.as_view(), name='confirm_change_email'),
    path('delete-account/', DeleteAccountView.as_view(), name='delete_account'),
    path('sessions/', ActiveSessionsView.as_view(), name='active_sessions'),
    path('sessions/revoke/', RevokeSessionView.as_view(), name='revoke_session'),
    path('sessions/revoke/<int:session_id>/', RevokeSessionView.as_view(), name='revoke_session_by_id'),
    path('notifications/preferences/', NotificationPreferencesView.as_view(), name='notification_preferences'),
    path('notifications/test/', TestSendEmailView.as_view(), name='notification_test'),
    path('notifications/test-email/', TestSendEmailView.as_view(), name='notification_test_email'),
    path('bug-reports/', BugReportView.as_view(), name='bug_reports'),
    
    # 2FA Endpoints
    path('2fa/setup/', SetupTwoFactorView.as_view(), name='two_factor_setup'),
    path('2fa/confirm-setup/', ConfirmTwoFactorView.as_view(), name='two_factor_confirm_setup'),
    path('2fa/disable/', DisableTwoFactorView.as_view(), name='two_factor_disable'),
    path('2fa/verify-login/', VerifyTwoFactorLoginView.as_view(), name='two_factor_verify_login'),
    path('2fa/resend-otp/', ResendTwoFactorOtpView.as_view(), name='two_factor_resend_otp'),
]

