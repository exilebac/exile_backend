from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from .models import Demande
from .serializers import DemandeSerializer
from conversations.models import Conversation, ConversationParticipant, Message

class DemandeViewSet(viewsets.ModelViewSet):
    serializer_class = DemandeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return Demande.objects.none()

        type_param = self.request.query_params.get('type')
        if type_param == 'envoyes':
            queryset = Demande.objects.filter(sender=user)
        elif type_param == 'recues':
            queryset = Demande.objects.filter(receiver=user)
        else:
            from django.db.models import Q
            queryset = Demande.objects.filter(Q(sender=user) | Q(receiver=user)).distinct()

        status = self.request.query_params.get('status')
        if status:
            queryset = queryset.filter(status=status)

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(message__icontains=search)

        return queryset.order_by('-created_at')

    def perform_create(self, serializer):
        demande = serializer.save(sender=self.request.user)
        try:
            channel_layer = get_channel_layer()
            if channel_layer:
                async_to_sync(channel_layer.group_send)(
                    f'user_{demande.receiver.id}',
                    {
                        'type': 'user.notification',
                        'data': {
                            'type': 'demande_received',
                            'demande_id': str(demande.id),
                            'sender_name': demande.sender.get_full_name() or demande.sender.username,
                        }
                    }
                )
        except Exception:
            pass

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

        # Vérifier si l'un des utilisateurs a bloqué l'autre
        from blocked.models import BlockedUser
        if BlockedUser.objects.filter(blocker=request.user, blocked=demande.sender).exists():
            return Response(
                {'error': 'Vous avez bloqué cet utilisateur. Débloquez-le avant d\'accepter sa demande.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if BlockedUser.objects.filter(blocker=demande.sender, blocked=request.user).exists():
            return Response(
                {'error': 'Cet utilisateur vous a bloqué. Impossible d\'accepter la demande.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Changer le statut
        demande.status = 'accepte'
        demande.save()
        
        # Trouver ou créer une conversation entre le sender et le receiver
        conversation = Conversation.objects.filter(participants=demande.sender).filter(participants=demande.receiver).distinct().first()
        if not conversation:
            conversation = Conversation.objects.create()
            conversation.participants.add(demande.sender, demande.receiver)
            ConversationParticipant.objects.create(conversation=conversation, user=demande.sender)
            ConversationParticipant.objects.create(conversation=conversation, user=demande.receiver)
            
            # Enregistrer le message de la demande originale comme premier message du sender
            if demande.message:
                Message.objects.create(
                    conversation=conversation,
                    sender=demande.sender,
                    content=demande.message
                )

        # Notifier le sender en temps réel via WebSocket
        channel_layer = get_channel_layer()
        room_group_name = f'chat_{conversation.id}'
        async_to_sync(channel_layer.group_send)(
            room_group_name,
            {
                'type': 'chat.request_accepted',
                'conversation_id': str(conversation.id),
                'accepted_by': demande.receiver.get_full_name() or demande.receiver.username,
                'sender_id': str(demande.sender.id),
            }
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
