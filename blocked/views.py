from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Q
from .models import BlockedUser
from .serializers import BlockedUserSerializer, BlockUserSerializer
from users.models import CustomUser

class BlockedUserViewSet(viewsets.ModelViewSet):
    serializer_class = BlockedUserSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        user = self.request.user
        return BlockedUser.objects.filter(blocker=user).select_related('blocked')
    
    def create(self, request, *args, **kwargs):
        """Block a user - supports blocked_id, blocked_user, blocked, user_id"""
        target = (
            request.data.get('blocked_id') or 
            request.data.get('blocked_user') or 
            request.data.get('blocked') or 
            request.data.get('user_id')
        )
        if isinstance(target, dict):
            target = target.get('id')
            
        if not target:
            return Response(
                {'error': 'blocked_id or blocked_user is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        try:
            blocked_id = int(target)
        except (TypeError, ValueError):
            return Response(
                {'error': 'ID d\'utilisateur invalide'},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        if blocked_id == request.user.id:
            return Response(
                {'error': 'You cannot block yourself'},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        try:
            target_user = CustomUser.objects.get(id=blocked_id)
        except CustomUser.DoesNotExist:
            return Response(
                {'error': 'User not found'},
                status=status.HTTP_404_NOT_FOUND
            )
            
        block_obj, created = BlockedUser.objects.get_or_create(
            blocker=request.user,
            blocked=target_user
        )
        
        # Record system message in conversation between users
        if created:
            self._record_block_event(request.user, target_user.id, 'blocked')

        serializer = self.get_serializer(block_obj)
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )
    
    @action(detail=False, methods=['post'])
    def block(self, request):
        """Block a user action"""
        return self.create(request)
    
    @action(detail=False, methods=['post', 'delete'])
    def unblock(self, request):
        """Unblock a user action"""
        target = (
            request.data.get('blocked_id') or 
            request.data.get('blocked_user') or 
            request.data.get('blocked') or 
            request.data.get('user_id') or
            request.query_params.get('blocked_id') or
            request.query_params.get('blocked_user') or
            request.query_params.get('blocked')
        )
        if isinstance(target, dict):
            target = target.get('id')
            
        if not target:
            return Response(
                {'error': 'blocked_id or blocked_user is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        try:
            blocked_id = int(target)
        except (TypeError, ValueError):
            return Response(
                {'error': 'ID d\'utilisateur invalide'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        deleted, _ = BlockedUser.objects.filter(
            blocker=request.user,
            blocked_id=blocked_id
        ).delete()
        
        if deleted:
            # Record system message in conversation between users
            self._record_block_event(request.user, blocked_id, 'unblocked')
            return Response({'status': 'user unblocked', 'unblocked_id': blocked_id})
        else:
            return Response(
                {'error': 'Block not found'},
                status=status.HTTP_404_NOT_FOUND
            )

    def _record_block_event(self, blocker, target_id, event_type):
        try:
            from django.utils import timezone
            from conversations.models import Conversation, Message
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer

            conv = Conversation.objects.filter(participants=blocker).filter(participants__id=target_id).distinct().first()
            if conv:
                now_iso = timezone.now().isoformat()
                content = f"[block_event:{event_type}|{blocker.id}|{now_iso}]"
                msg = Message.objects.create(
                    conversation=conv,
                    sender=blocker,
                    content=content
                )
                channel_layer = get_channel_layer()
                if channel_layer:
                    async_to_sync(channel_layer.group_send)(
                        f'chat_{conv.id}',
                        {
                            'type': 'chat.message',
                            'id': str(msg.id),
                            'message_id': str(msg.id),
                            'conversation': int(conv.id),
                            'conversation_id': str(conv.id),
                            'content': content,
                            'sender': {
                                'id': blocker.id,
                                'username': blocker.username,
                                'full_name': blocker.get_full_name() or blocker.username,
                            },
                            'sender_id': str(blocker.id),
                            'created_at': now_iso,
                            'read': True,
                        }
                    )
        except Exception as e:
            print(f"Error recording block event message: {e}")


    def destroy(self, request, *args, **kwargs):
        """Support deleting by block ID or target user ID"""
        pk = kwargs.get('pk')
        if pk:
            deleted, _ = BlockedUser.objects.filter(
                blocker=request.user
            ).filter(Q(id=pk) | Q(blocked_id=pk)).delete()
            if deleted:
                return Response(status=status.HTTP_204_NO_CONTENT)
            return Response(
                {'error': 'Block not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        return self.unblock(request)

    @action(detail=False, methods=['get'])
    def check(self, request):
        """Check if a specific user is blocked (either direction)"""
        target = request.query_params.get('user_id')
        if not target:
            return Response({'error': 'user_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            target_id = int(target)
        except (TypeError, ValueError):
            return Response({'error': 'ID invalide'}, status=status.HTTP_400_BAD_REQUEST)

        blocked_by_me = BlockedUser.objects.filter(blocker=request.user, blocked_id=target_id).exists()
        blocked_by_them = BlockedUser.objects.filter(blocker_id=target_id, blocked=request.user).exists()
        return Response({
            'is_blocked': blocked_by_me or blocked_by_them,
            'blocked_by_me': blocked_by_me,
            'blocked_by_them': blocked_by_them
        })


