from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db import transaction
from django.contrib.auth import get_user_model
from .models import Abonnement, Favoris
from .serializers import AbonnementSerializer, FavorisSerializer
from accueil.models import Video

User = get_user_model()

class AbonnementViewSet(viewsets.ModelViewSet):
    serializer_class = AbonnementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return Abonnement.objects.filter(user=user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=False, methods=['post'], url_path='toggle')
    def toggle(self, request):
        """
        Bascule atomique d'abonnement à un professionnel avec protection anti-doublon.
        """
        professionnel_id = request.data.get('professionnel_id') or request.data.get('user_id') or request.data.get('target_user_id')
        if not professionnel_id:
            return Response({"error": "Identifiant du professionnel requis."}, status=status.HTTP_400_BAD_REQUEST)

        target_user = User.objects.filter(pk=professionnel_id).first()
        if not target_user:
            return Response({"error": "Professionnel introuvable."}, status=status.HTTP_404_NOT_FOUND)

        if target_user == request.user:
            return Response({"error": "Vous ne pouvez pas vous abonner à vous-même."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            sub = Abonnement.objects.filter(user=request.user, professionnel=target_user).first()
            if sub:
                sub.delete()
                is_subscribed = False
            else:
                Abonnement.objects.create(user=request.user, professionnel=target_user)
                is_subscribed = True

            count = Abonnement.objects.filter(professionnel=target_user).count()

        return Response({
            "is_subscribed": is_subscribed,
            "subscribers_count": count,
            "professionnel_id": target_user.id
        })

    @action(detail=False, methods=['get'], url_path='subscribers')
    def subscribers(self, request):
        """Retourne la liste des abonnés de l'utilisateur connecté"""
        from profil.models import Profil
        try:
            user_profile = Profil.objects.get(user=request.user)
            subscribers_count = Abonnement.objects.filter(professionnel=request.user).count()
            return Response({
                'count': subscribers_count,
                'subscribers': list(Abonnement.objects.filter(professionnel=request.user).values_list('user__username', flat=True))
            })
        except Profil.DoesNotExist:
            return Response({'count': 0, 'subscribers': []})

class FavorisViewSet(viewsets.ModelViewSet):
    serializer_class = FavorisSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return Favoris.objects.filter(user=user)

# Feed (Tous)
class FeedViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['get'])
    def tous(self, request):
        user = request.user
        abonnements = Abonnement.objects.filter(user=user).values_list('professionnel', flat=True)
        videos = Video.objects.filter(owner__in=abonnements, is_public=True)
        favoris = Favoris.objects.filter(user=user)
        return Response({
            "videos": [v.title for v in videos],
            "favoris": [f.video.title for f in favoris],
            "suggestions": ["Suggestion 1", "Suggestion 2"]
        })
