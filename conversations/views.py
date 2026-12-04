from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Q
from .models import Conversation, Message, ConversationParticipant
from .serializers import (
    ConversationSerializer, 
    MessageSerializer, 
    CreateConversationSerializer,
    CreateMessageSerializer
)

class ConversationViewSet(viewsets.ModelViewSet):
    serializer_class = ConversationSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return Conversation.objects.none()
        return Conversation.objects.filter(participants=user).distinct()
    
    def perform_create(self, serializer):
        # Add current user to participants
        conversation = serializer.save()
        conversation.participants.add(self.request.user)
    
    @action(detail=False, methods=['post'])
    def start(self, request):
        """Start a new conversation with a user"""
        serializer = CreateConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        participant_id = serializer.validated_data['participant_id']
        initial_message = serializer.validated_data.get('initial_message', '')
        
        # 1. Vérifier si l'un des utilisateurs est bloqué
        try:
            from blocked.models import BlockedUser
            if BlockedUser.objects.filter(blocker_id=participant_id, blocked=request.user).exists():
                return Response({"error": "Vous ne pouvez pas contacter cet utilisateur."}, status=status.HTTP_403_FORBIDDEN)
            if BlockedUser.objects.filter(blocker=request.user, blocked_id=participant_id).exists():
                return Response({"error": "Vous avez bloqué cet utilisateur. Débloquez-le d'abord pour le contacter."}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            pass

        # 2. Vérifier les permissions de contact (Qui peut me contacter ?)
        try:
            from profil.models import Profil
            target_profile = Profil.objects.filter(user_id=participant_id).first()
            if target_profile:
                wcc = getattr(target_profile, 'who_can_contact', 'everyone')
                if wcc == 'nobody':
                    return Response({"error": "Cet utilisateur n'accepte pas de messages privés."}, status=status.HTTP_403_FORBIDDEN)
                elif wcc == 'followers':
                    from abonnement.models import Abonnement
                    is_follower = Abonnement.objects.filter(user=request.user, professionnel_id=participant_id).exists()
                    if not is_follower:
                        return Response({"error": "Cet utilisateur n'accepte que les messages de ses abonnés."}, status=status.HTTP_403_FORBIDDEN)
                elif wcc == 'verified_pro':
                    if not (getattr(request.user, 'profession', None) or getattr(request.user, 'is_staff', False)):
                        return Response({"error": "Cet utilisateur n'accepte que les messages de professionnels vérifiés."}, status=status.HTTP_403_FORBIDDEN)
        except Exception:
            pass

        # Check if conversation already exists between these users
        existing = Conversation.objects.filter(participants=request.user).filter(
            participants__id=participant_id
        ).distinct().first()
        
        if existing:
            # Ne créer de message initial que si la conversation est vide
            if initial_message and not existing.messages.exists():
                Message.objects.create(
                    conversation=existing,
                    sender=request.user,
                    content=initial_message
                )
            return Response(ConversationSerializer(existing, context={'request': request}).data)
        
        # Create new conversation
        conversation = Conversation.objects.create()
        conversation.participants.add(request.user, participant_id)
        
        # Add participant info
        ConversationParticipant.objects.create(conversation=conversation, user=request.user)
        ConversationParticipant.objects.create(conversation=conversation, user_id=participant_id)
        
        # Send initial message if provided
        if initial_message:
            Message.objects.create(
                conversation=conversation,
                sender=request.user,
                content=initial_message
            )
        
        return Response(
            ConversationSerializer(conversation, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )
    
    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        """Mark conversation as read for current user"""
        conversation = self.get_object()
        participant_info = conversation.participant_info.filter(user=request.user).first()
        
        if participant_info:
            from django.utils import timezone
            participant_info.last_read_at = timezone.now()
            participant_info.save()
        
        # Mark all messages as read
        conversation.messages.exclude(sender=request.user).update(read=True)

        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            channel_layer = get_channel_layer()
            if channel_layer:
                async_to_sync(channel_layer.group_send)(
                    f'chat_{conversation.id}',
                    {
                        'type': 'chat.read',
                        'user_id': str(request.user.id),
                        'conversation_id': str(conversation.id),
                    }
                )
        except Exception:
            pass

        return Response({'status': 'marked as read'})
    
    @action(detail=True, methods=['post'])
    def toggle_pin(self, request, pk=None):
        """Toggle conversation pin status"""
        conversation = self.get_object()
        conversation.is_pinned = not conversation.is_pinned
        conversation.save()
        return Response({'is_pinned': conversation.is_pinned})

    @action(detail=True, methods=['post'])
    def toggle_archive(self, request, pk=None):
        """Toggle conversation archive status"""
        conversation = self.get_object()
        conversation.is_archived = not conversation.is_archived
        conversation.save()
        return Response({'is_archived': conversation.is_archived})

class MessageViewSet(viewsets.ModelViewSet):
    serializer_class = MessageSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        conversation_id = self.request.query_params.get('conversation')
        if conversation_id:
            return Message.objects.filter(conversation_id=conversation_id)
        return Message.objects.filter(conversation__participants=self.request.user)
    
    def perform_create(self, serializer):
        conversation = serializer.validated_data['conversation']
        
        # Check if user is participant
        if not conversation.participants.filter(id=self.request.user.id).exists():
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('Vous ne participez pas à cette conversation')

        # Check if user is blocked
        from blocked.models import BlockedUser
        from rest_framework.exceptions import PermissionDenied
        other_participants = conversation.participants.exclude(id=self.request.user.id)
        if BlockedUser.objects.filter(blocker=self.request.user, blocked__in=other_participants).exists():
            raise PermissionDenied('Vous avez bloqué cet utilisateur. Vous ne pouvez plus lui envoyer de messages.')
        if BlockedUser.objects.filter(blocker__in=other_participants, blocked=self.request.user).exists():
            raise PermissionDenied('Cet utilisateur vous a bloqué. Vous ne pouvez plus lui envoyer de messages.')
        
        msg = serializer.save(sender=self.request.user)
        conversation.save()

        # Broadcast to WebSocket group in real time
        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            from conversations.serializers import get_user_avatar_url

            channel_layer = get_channel_layer()
            if channel_layer:
                avatar = get_user_avatar_url(self.request.user) or ''
                reply_preview_data = None
                if msg.reply_to:
                    reply_preview_data = {
                        'sender_name': msg.reply_to.sender.full_name or msg.reply_to.sender.username,
                        'content': msg.reply_to.content
                    }
                async_to_sync(channel_layer.group_send)(
                    f'chat_{conversation.id}',
                    {
                        'type': 'chat.message',
                        'id': str(msg.id),
                        'message_id': str(msg.id),
                        'conversation': int(conversation.id),
                        'conversation_id': str(conversation.id),
                        'content': msg.content,
                        'sender': {
                            'id': self.request.user.id,
                            'username': self.request.user.username,
                            'full_name': self.request.user.get_full_name() or self.request.user.username,
                            'avatar_url': avatar,
                        },
                        'sender_id': str(self.request.user.id),
                        'sender_name': self.request.user.get_full_name() or self.request.user.username,
                        'sender_username': self.request.user.username,
                        'sender_avatar': avatar,
                        'created_at': msg.created_at.isoformat(),
                        'read': False,
                        'is_important': msg.is_important,
                        'reply_to_id': str(msg.reply_to.id) if msg.reply_to else None,
                        'reply_preview': reply_preview_data,
                    }
                )
        except Exception as e:
            print(f"Error broadcasting message via channel_layer: {e}")
    
    @action(detail=False, methods=['get'])
    def important(self, request):
        """Get all important messages for the current user"""
        important_messages = Message.objects.filter(
            conversation__participants=request.user,
            is_important=True
        ).select_related('sender', 'conversation')
        
        serializer = MessageSerializer(important_messages, many=True)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'])
    def mark_important(self, request, pk=None):
        """Toggle message importance"""
        message = self.get_object()
        if message.sender != request.user:
            return Response(
                {'error': 'You can only mark your own messages'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        message.is_important = not message.is_important
        message.save()
        return Response({'is_important': message.is_important})

