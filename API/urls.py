from django.urls import path, include
from demande.views import DemandeViewSet
from rest_framework.routers import DefaultRouter

# Créer un router pour les demandes avec l'URL correcte
demande_router = DefaultRouter()
demande_router.register(r'', DemandeViewSet, basename='demande')

from rest_framework_simplejwt.views import TokenRefreshView
from users.views import CustomLoginView, VerifyTwoFactorLoginView, GoogleAuthView

urlpatterns = [
    path('auth/google/', GoogleAuthView.as_view(), name='api_auth_google'),
    path('users/', include('users.urls')),
    path('login/', CustomLoginView.as_view(), name='api_login'),
    path('login/verify-2fa/', VerifyTwoFactorLoginView.as_view(), name='api_login_verify_2fa'),
    path('token/refresh/', TokenRefreshView.as_view(), name='api_token_refresh'),
    path('accueil/', include('accueil.urls')),
    path('demandes/', include(demande_router.urls)),
    path('evenement/', include('evenement.urls')),
    path('abonnement/', include('abonnement.urls')),
    path('profil/', include('profil.urls')),

    path('activities/', include('activities.urls')),
    path('badges/', include('badges.urls')),
    path('conversations/', include('conversations.urls')),
    path('blocked/', include('blocked.urls')),
    path('pub/annonces/', __import__('API.views', fromlist=['pub_annonces_view']).pub_annonces_view, name='pub_annonces'),
    path('pub/annonces/click/', __import__('API.views', fromlist=['pub_click_view']).pub_click_view, name='pub_click'),
    path('pub/annonces/impression/', __import__('API.views', fromlist=['pub_impression_view']).pub_impression_view, name='pub_impression'),
    path('pub/annonces/upload/', __import__('API.views', fromlist=['pub_media_upload_view']).pub_media_upload_view, name='pub_media_upload'),
    path('pub/annonces/inquiry/', __import__('API.views', fromlist=['pub_inquiry_view']).pub_inquiry_view, name='pub_inquiry'),
    path('pub/config/', __import__('API.views', fromlist=['pub_config_view']).pub_config_view, name='pub_config'),
    path('pub/annonces/notifications/', __import__('API.views', fromlist=['pub_notifications_view']).pub_notifications_view, name='pub_notifications'),
    path('notifications/', __import__('API.views', fromlist=['notifications_view']).notifications_view, name='notifications'),
    path('notifications/<str:notif_id>/', __import__('API.views', fromlist=['notification_detail_view']).notification_detail_view, name='notification_detail'),
    path('notifications/mark-all-read/', __import__('API.views', fromlist=['notification_mark_all_read_view']).notification_mark_all_read_view, name='notification_mark_all_read'),

    # Stealth Vault Security Routes
    path('vault/verify-session', __import__('API.views', fromlist=['vault_verify_session_view']).vault_verify_session_view, name='vault_verify_session'),
    path('vault/auth', __import__('API.views', fromlist=['vault_auth_view']).vault_auth_view, name='vault_auth'),
    path('vault/logout', __import__('API.views', fromlist=['vault_logout_view']).vault_logout_view, name='vault_logout'),

    # Vault Users Management Endpoints (15 Features)
    path('vault/users', __import__('API.views', fromlist=['vault_users_list_view']).vault_users_list_view, name='vault_users_list'),
    path('vault/users/', __import__('API.views', fromlist=['vault_users_list_view']).vault_users_list_view, name='vault_users_list_slash'),
    path('vault/users/<str:user_id>/toggle-badge', __import__('API.views', fromlist=['vault_user_toggle_badge_view']).vault_user_toggle_badge_view, name='vault_user_toggle_badge'),
    path('vault/users/<str:user_id>/toggle-badge/', __import__('API.views', fromlist=['vault_user_toggle_badge_view']).vault_user_toggle_badge_view, name='vault_user_toggle_badge_slash'),
    path('vault/users/<str:user_id>/change-status', __import__('API.views', fromlist=['vault_user_change_status_view']).vault_user_change_status_view, name='vault_user_change_status'),
    path('vault/users/<str:user_id>/change-status/', __import__('API.views', fromlist=['vault_user_change_status_view']).vault_user_change_status_view, name='vault_user_change_status_slash'),
    path('vault/users/<str:user_id>/reset-password', __import__('API.views', fromlist=['vault_user_reset_password_view']).vault_user_reset_password_view, name='vault_user_reset_password'),
    path('vault/users/<str:user_id>/reset-password/', __import__('API.views', fromlist=['vault_user_reset_password_view']).vault_user_reset_password_view, name='vault_user_reset_password_slash'),
    path('vault/users/<str:user_id>/send-message', __import__('API.views', fromlist=['vault_user_send_message_view']).vault_user_send_message_view, name='vault_user_send_message'),
    path('vault/users/<str:user_id>/send-message/', __import__('API.views', fromlist=['vault_user_send_message_view']).vault_user_send_message_view, name='vault_user_send_message_slash'),
    path('vault/users/notify-unverified', __import__('API.views', fromlist=['vault_users_notify_unverified_view']).vault_users_notify_unverified_view, name='vault_users_notify_unverified'),
    path('vault/users/notify-unverified/', __import__('API.views', fromlist=['vault_users_notify_unverified_view']).vault_users_notify_unverified_view, name='vault_users_notify_unverified_slash'),
    path('vault/users/merge', __import__('API.views', fromlist=['vault_user_merge_view']).vault_user_merge_view, name='vault_user_merge'),
    path('vault/users/merge/', __import__('API.views', fromlist=['vault_user_merge_view']).vault_user_merge_view, name='vault_user_merge_slash'),
    path('vault/flush-cache', __import__('API.views', fromlist=['vault_flush_cache_view']).vault_flush_cache_view, name='vault_flush_cache'),
    path('vault/flush-cache/', __import__('API.views', fromlist=['vault_flush_cache_view']).vault_flush_cache_view, name='vault_flush_cache_slash'),

    # Vault Real Overview, Analytics, Broadcast & System Settings
    path('vault/overview-stats', __import__('API.views', fromlist=['vault_overview_stats_view']).vault_overview_stats_view, name='vault_overview_stats'),
    path('vault/overview-stats/', __import__('API.views', fromlist=['vault_overview_stats_view']).vault_overview_stats_view, name='vault_overview_stats_slash'),
    path('vault/analytics', __import__('API.views', fromlist=['vault_analytics_view']).vault_analytics_view, name='vault_analytics'),
    path('vault/analytics/', __import__('API.views', fromlist=['vault_analytics_view']).vault_analytics_view, name='vault_analytics_slash'),
    path('vault/broadcast', __import__('API.views', fromlist=['vault_broadcast_notification_view']).vault_broadcast_notification_view, name='vault_broadcast'),
    path('vault/broadcast/', __import__('API.views', fromlist=['vault_broadcast_notification_view']).vault_broadcast_notification_view, name='vault_broadcast_slash'),
    path('vault/system-settings', __import__('API.views', fromlist=['vault_system_settings_view']).vault_system_settings_view, name='vault_system_settings'),
    path('vault/system-settings/', __import__('API.views', fromlist=['vault_system_settings_view']).vault_system_settings_view, name='vault_system_settings_slash'),
    path('vault/system-settings/avatar', __import__('API.views', fromlist=['vault_admin_avatar_upload_view']).vault_admin_avatar_upload_view, name='vault_admin_avatar_upload'),
    path('vault/system-settings/avatar/', __import__('API.views', fromlist=['vault_admin_avatar_upload_view']).vault_admin_avatar_upload_view, name='vault_admin_avatar_upload_slash'),

    # Vault Content Reports & Moderation
    path('vault/reports', __import__('API.views', fromlist=['vault_reports_list_view']).vault_reports_list_view, name='vault_reports_list'),
    path('vault/reports/', __import__('API.views', fromlist=['vault_reports_list_view']).vault_reports_list_view, name='vault_reports_list_slash'),
    path('vault/reports/<str:report_id>/action', __import__('API.views', fromlist=['vault_report_action_view']).vault_report_action_view, name='vault_report_action'),
    path('vault/reports/<str:report_id>/action/', __import__('API.views', fromlist=['vault_report_action_view']).vault_report_action_view, name='vault_report_action_slash'),
    path('content/reports', __import__('API.views', fromlist=['content_report_create_view']).content_report_create_view, name='content_report_create'),
    path('content/reports/', __import__('API.views', fromlist=['content_report_create_view']).content_report_create_view, name='content_report_create_slash'),

    # Vault Corbeille Pro Endpoints (Exclusivement Module Professionnel)
    path('vault/trash', __import__('API.views', fromlist=['vault_trash_list_view']).vault_trash_list_view, name='vault_trash_list'),
    path('vault/trash/', __import__('API.views', fromlist=['vault_trash_list_view']).vault_trash_list_view, name='vault_trash_list_slash'),
    path('vault/trash/<int:item_id>/restore', __import__('API.views', fromlist=['vault_trash_restore_view']).vault_trash_restore_view, name='vault_trash_restore'),
    path('vault/trash/<int:item_id>/purge', __import__('API.views', fromlist=['vault_trash_purge_view']).vault_trash_purge_view, name='vault_trash_purge'),
    path('vault/trash/empty', __import__('API.views', fromlist=['vault_trash_empty_view']).vault_trash_empty_view, name='vault_trash_empty'),
    path('vault/users/<str:user_id>/soft-delete', __import__('API.views', fromlist=['vault_user_soft_delete_view']).vault_user_soft_delete_view, name='vault_user_soft_delete'),
]


