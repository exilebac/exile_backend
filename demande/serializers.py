from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Demande
from conversations.models import Conversation, Message

User = get_user_model()


import os
from django.conf import settings

def get_user_avatar_url(user):
    try:
        profil = getattr(user, 'profil', None)
        if profil and profil.photo:
            photo = str(profil.photo).strip()
            if photo.startswith('http://') or photo.startswith('https://') or photo.startswith('data:'):
                return photo
            if photo.startswith('/media/'):
                return photo

            clean_name = photo.lstrip('/')
            # 1. Vérifier si le fichier existe en local dans MEDIA_ROOT
            try:
                local_img = os.path.join(settings.MEDIA_ROOT, 'images', clean_name)
                local_dir = os.path.join(settings.MEDIA_ROOT, clean_name)
                if os.path.exists(local_img):
                    return f"/media/images/{clean_name}"
                if os.path.exists(local_dir):
                    return f"/media/{clean_name}"
            except Exception:
                pass

            # 2. Supabase signé si configuré
            try:
                from API.services.supabase_service import supabase
                if supabase:
                    result = supabase.storage.from_("Exile_images").create_signed_url(clean_name, 86400)
                    if isinstance(result, dict):
                        signed = result.get('signed_url') or result.get('signedUrl') or result.get('signedURL')
                        if signed:
                            return signed
                    if isinstance(result, str) and result.startswith('http'):
                        return result
            except Exception:
                pass

            return f"/media/images/{clean_name}"
    except Exception:
        pass
    return None


class DemandeSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    receiver = serializers.SerializerMethodField()
    sender_id = serializers.IntegerField(source='sender.id', read_only=True)
    receiver_id = serializers.IntegerField(source='receiver.id', read_only=True)
    receiver_username = serializers.CharField(write_only=True, required=True)
    conversation_id = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    is_blocked = serializers.SerializerMethodField()
    blocked_by_me = serializers.SerializerMethodField()

    def get_is_blocked(self, obj):
        try:
            request = self.context.get('request')
            if not request or not request.user.is_authenticated:
                return False
            from blocked.models import BlockedUser
            from django.db.models import Q
            u = request.user
            other = obj.receiver if obj.sender == u else obj.sender
            return BlockedUser.objects.filter(
                Q(blocker=u, blocked=other) | Q(blocker=other, blocked=u)
            ).exists()
        except Exception:
            return False

    def get_blocked_by_me(self, obj):
        try:
            request = self.context.get('request')
            if not request or not request.user.is_authenticated:
                return False
            from blocked.models import BlockedUser
            u = request.user
            other = obj.receiver if obj.sender == u else obj.sender
            return BlockedUser.objects.filter(blocker=u, blocked=other).exists()
        except Exception:
            return False

    def get_sender(self, obj):
        return {
            'id': obj.sender.id,
            'username': obj.sender.username,
            'full_name': obj.sender.full_name,
            'avatar_url': get_user_avatar_url(obj.sender)
        }

    def get_receiver(self, obj):
        return {
            'id': obj.receiver.id,
            'username': obj.receiver.username,
            'full_name': obj.receiver.full_name,
            'avatar_url': get_user_avatar_url(obj.receiver)
        }

    def get_conversation_id(self, obj):
        try:
            conv = Conversation.objects.filter(participants=obj.sender).filter(participants=obj.receiver).first()
            if conv:
                return conv.id
        except Exception:
            pass
        return None

    def get_last_message(self, obj):
        try:
            conv = Conversation.objects.filter(participants=obj.sender).filter(participants=obj.receiver).first()
            if conv:
                last_msg = conv.messages.last()
                if last_msg:
                    return {
                        'id': last_msg.id,
                        'content': last_msg.content,
                        'sender_id': last_msg.sender_id,
                        'created_at': last_msg.created_at,
                        'read': last_msg.read
                    }
            if obj.message:
                return {
                    'id': f"demande_{obj.id}",
                    'content': obj.message,
                    'sender_id': obj.sender_id,
                    'created_at': obj.created_at,
                    'read': False
                }
        except Exception:
            pass
        return None

    class Meta:
        model = Demande
        fields = [
            'id', 'sender', 'receiver', 'sender_id', 'receiver_id',
            'receiver_username', 'message', 'status', 'created_at',
            'conversation_id', 'last_message', 'is_blocked', 'blocked_by_me'
        ]
        extra_kwargs = {
            'sender': {'read_only': True},
            'receiver': {'read_only': True}
        }

    def create(self, validated_data):
        receiver_username = validated_data.pop('receiver_username')
        sender = self.context['request'].user

        try:
            receiver = User.objects.get(username=receiver_username)
        except User.DoesNotExist:
            raise serializers.ValidationError({'receiver_username': 'Utilisateur non trouvé'})

        if sender == receiver:
            raise serializers.ValidationError({'receiver_username': 'Vous ne pouvez pas envoyer de demande à vous-même'})

        # Block checks
        from blocked.models import BlockedUser
        if BlockedUser.objects.filter(blocker=sender, blocked=receiver).exists():
            raise serializers.ValidationError({'detail': 'Vous avez bloqué cet utilisateur. Débloquez-le pour lui envoyer une demande.'})

        if BlockedUser.objects.filter(blocker=receiver, blocked=sender).exists():
            raise serializers.ValidationError({'detail': 'Cet utilisateur vous a bloqué. Impossible de lui envoyer une demande.'})

        message_content = validated_data['message']

        demande = Demande.objects.create(
            sender=sender,
            receiver=receiver,
            message=message_content,
            status='envoye'
        )

        # Créer ou rattacher immédiatement la conversation
        from conversations.models import Conversation, ConversationParticipant, Message
        conv = Conversation.objects.filter(participants=sender).filter(participants=receiver).first()
        if not conv:
            conv = Conversation.objects.create()
            conv.participants.add(sender, receiver)
            ConversationParticipant.objects.create(conversation=conv, user=sender)
            ConversationParticipant.objects.create(conversation=conv, user=receiver)

        if message_content and not conv.messages.filter(sender=sender, content=message_content).exists():
            msg = Message.objects.create(
                conversation=conv,
                sender=sender,
                content=message_content
            )
            try:
                from asgiref.sync import async_to_sync
                from channels.layers import get_channel_layer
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
                            'content': msg.content,
                            'sender': {
                                'id': sender.id,
                                'username': sender.username,
                                'full_name': sender.get_full_name() or sender.username,
                                'avatar_url': get_user_avatar_url(sender) or '',
                            },
                            'sender_id': str(sender.id),
                            'sender_name': sender.get_full_name() or sender.username,
                            'sender_username': sender.username,
                            'sender_avatar': get_user_avatar_url(sender) or '',
                            'created_at': msg.created_at.isoformat(),
                            'read': False,
                            'is_important': False,
                            'reply_to_id': None,
                        }
                    )
            except Exception as e:
                print(f"Error broadcasting initial message: {e}")

        return demande
