from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Demande
from .serializers import DemandeSerializer
from conversations.models import Conversation, ConversationParticipant, Message

class DemandeViewSet(viewsets.ModelViewSet):
    serializer_class = DemandeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        # Filtration par type (envoyes/recues)
        type_param = self.request.query_params.get('type')
        
        if type_param == 'envoyes':
            queryset = Demande.objects.filter(sender=user)
        elif type_param == 'recues':
            queryset = Demande.objects.filter(receiver=user)
        else:
            # Tous : demandes envoyées et reçues
            queryset = Demande.objects.filter(sender=user) | Demande.objects.filter(receiver=user)

        # filtre selon onglet (status)
        status = self.request.query_params.get('status')
        if status:
            queryset = queryset.filter(status=status)

        # barre de recherche adapte selon onglet
        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(message__icontains=search)

        return queryset.order_by('-created_at')

    def perform_create(self, serializer):
        serializer.save(sender=self.request.user)

    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        """Accepter une demande et créer une conversation"""
        demande = self.get_object()
        
        # Vérifier que l'utilisateur est le receiver
        if demande.receiver != request.user:
            return Response(
                {'error': 'Vous ne pouvez accepter que les demandes qui vous sont adressées'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Vérifier que la demande est en attente
        if demande.status != 'envoye':
            return Response(
                {'error': 'Cette demande ne peut plus être acceptée'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Changer le statut
        demande.status = 'accepte'
        demande.save()
        
        # Créer une conversation entre le sender et le receiver
        conversation = Conversation.objects.create()
        conversation.participants.add(demande.sender, demande.receiver)
        
        # Ajouter les infos de participants
        ConversationParticipant.objects.create(conversation=conversation, user=demande.sender)
        ConversationParticipant.objects.create(conversation=conversation, user=demande.receiver)
        
        # Envoyer un message initial automatique
        Message.objects.create(
            conversation=conversation,
            sender=demande.receiver,
            content=f"Demande acceptée. Message original: {demande.message}"
        )
        
        return Response({'message': 'Demande acceptée avec succès', 'conversation_id': conversation.id}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Refuser une demande"""
        demande = self.get_object()
        
        # Vérifier que l'utilisateur est le receiver
        if demande.receiver != request.user:
            return Response(
                {'error': 'Vous ne pouvez refuser que les demandes qui vous sont adressées'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Vérifier que la demande est en attente
        if demande.status != 'envoye':
            return Response(
                {'error': 'Cette demande ne peut plus être refusée'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Changer le statut
        demande.status = 'refuse'
        demande.save()
        
        return Response({'message': 'Demande refusée'}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Annuler une demande envoyée"""
        demande = self.get_object()
        
        # Vérifier que l'utilisateur est le sender
        if demande.sender != request.user:
            return Response(
                {'error': 'Vous ne pouvez annuler que vos propres demandes'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Vérifier que la demande est en attente
        if demande.status != 'envoye':
            return Response(
                {'error': 'Cette demande ne peut plus être annulée'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Changer le statut
        demande.status = 'annule'
        demande.save()
        
        return Response({'message': 'Demande annulée'}, status=status.HTTP_200_OK)
