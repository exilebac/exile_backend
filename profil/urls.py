from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ProfilViewSet, SkillViewSet

router = DefaultRouter()
router.register(r'profils', ProfilViewSet, basename='profil')
router.register(r'skills', SkillViewSet, basename='skill')

urlpatterns = [
    path('', include(router.urls)),
]
