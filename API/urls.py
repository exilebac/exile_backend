from django.urls import path, include
from demande.views import DemandeViewSet
from rest_framework.routers import DefaultRouter

# Créer un router pour les demandes avec l'URL correcte
demande_router = DefaultRouter()
demande_router.register(r'', DemandeViewSet, basename='demande')

from rest_framework_simplejwt.views import TokenRefreshView
from users.views import CustomLoginView

urlpatterns = [
    path('users/', include('users.urls')),
    path('login/', CustomLoginView.as_view(), name='api_login'),
    path('token/refresh/', TokenRefreshView.as_view(), name='api_token_refresh'),
    path('accueil/', include('accueil.urls')),
    path('demandes/', include(demande_router.urls)),
    path('evenement/', include('evenement.urls')),
    path('abonnement/', include('abonnement.urls')),
    path('profil/', include('profil.urls')),

    path('activities/', include('activities.urls')),
    path('badges/', include('badges.urls')),
    path('conversations/', include('conversations.urls')),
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
]
