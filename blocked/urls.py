from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import BlockedUserViewSet

router = DefaultRouter()
router.register(r'blocked-users', BlockedUserViewSet, basename='blocked_users')
router.register(r'blocked', BlockedUserViewSet, basename='blocked')
router.register(r'', BlockedUserViewSet, basename='blocked_root')

urlpatterns = [
    path('blocked-users/', BlockedUserViewSet.as_view({'get': 'list', 'post': 'create', 'delete': 'unblock'})),
    path('', include(router.urls)),
]

