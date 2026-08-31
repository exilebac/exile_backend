from django.db import models
from rest_framework import viewsets, permissions
from .models import Evenement
from .serializers import EvenementSerializer

class EvenementViewSet(viewsets.ModelViewSet):
    serializer_class = EvenementSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Evenement.objects.select_related('owner').all()

        # Si utilisateur filtre ses propres événements
        owner_id = self.request.query_params.get('owner')
        if owner_id:
            queryset = queryset.filter(owner_id=owner_id)

        # Filtre selon statut (publier, brouillon, live)
        status_param = self.request.query_params.get('status')
        if status_param:
            queryset = queryset.filter(status=status_param)

        # Barre de recherche (nom, titre, description)
        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                models.Q(name__icontains=search) |
                models.Q(title__icontains=search) |
                models.Q(description__icontains=search)
            )

        return queryset.order_by('-date_debut')

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)
