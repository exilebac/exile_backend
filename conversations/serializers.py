from rest_framework import serializers
from .models import Conversation, Message, ConversationParticipant
from users.models import CustomUser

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

class UserSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    uuid = serializers.SerializerMethodField()
    is_online = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = ['id', 'uuid', 'username', 'full_name', 'avatar_url', 'is_online']

    def get_uuid(self, obj):
        return str(obj.id)

    def get_avatar_url(self, obj):
        return get_user_avatar_url(obj)

    def get_is_online(self, obj):
        try:
            # Même logique exacte que le Dashboard Admin X-Vault
            from API.views import get_all_online_user_ids
            from API.vault_consumers import ONLINE_USER_UUIDS
            all_online = get_all_online_user_ids()
            if obj.id in all_online:
                return True
            obj_id = str(obj.id)
            obj_uuid = str(getattr(obj, 'uuid', ''))
            return (obj_id in ONLINE_USER_UUIDS) or (bool(obj_uuid) and obj_uuid in ONLINE_USER_UUIDS)
        except Exception:
            return False

class ConversationParticipantSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    
    class Meta:
        model = ConversationParticipant
        fields = ['id', 'user', 'last_read_at']

class MessageSerializer(serializers.ModelSerializer):
    sender = UserSerializer(read_only=True)
    sender_id = serializers.IntegerField(source='sender.id', read_only=True)
    sender_username = serializers.CharField(source='sender.username', read_only=True)
    sender_name = serializers.CharField(source='sender.full_name', read_only=True)
    sender_avatar = serializers.SerializerMethodField()
    reply_to_id = serializers.PrimaryKeyRelatedField(
        source='reply_to',
        queryset=Message.objects.all(),
        required=False,
        allow_null=True
    )
    reply_preview = serializers.SerializerMethodField()

    def get_sender_avatar(self, obj):
        return get_user_avatar_url(obj.sender)

    def get_reply_preview(self, obj):
        if obj.reply_to:
            return {
                'sender_name': obj.reply_to.sender.full_name or obj.reply_to.sender.username,
                'content': obj.reply_to.content
            }
        return None
    
    class Meta:
        model = Message
        fields = [
            'id', 'conversation', 'sender', 'sender_id', 'sender_username',
            'sender_name', 'sender_avatar', 'content', 'reply_to', 'reply_to_id',
            'reply_preview', 'is_important', 'read', 'created_at'
        ]
        read_only_fields = ['sender', 'created_at']

class ConversationSerializer(serializers.ModelSerializer):
    participants = UserSerializer(many=True, read_only=True)
    messages = MessageSerializer(many=True, read_only=True)
    participant_info = ConversationParticipantSerializer(many=True, read_only=True)
    last_message = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()
    is_blocked = serializers.SerializerMethodField()
    blocked_by_me = serializers.SerializerMethodField()
    
    class Meta:
        model = Conversation
        fields = [
            'id', 'participants', 'messages', 'participant_info', 'is_pinned',
            'is_archived', 'created_at', 'updated_at', 'last_message', 'unread_count',
            'is_blocked', 'blocked_by_me'
        ]
    
    def get_is_blocked(self, obj):
        try:
            request = self.context.get('request')
            if not request or not request.user or not request.user.is_authenticated:
                return False
            from blocked.models import BlockedUser
            from django.db.models import Q
            others = obj.participants.exclude(id=request.user.id)
            return BlockedUser.objects.filter(
                Q(blocker=request.user, blocked__in=others) |
                Q(blocker__in=others, blocked=request.user)
            ).exists()
        except Exception:
            return False

    def get_blocked_by_me(self, obj):
        try:
            request = self.context.get('request')
            if not request or not request.user or not request.user.is_authenticated:
                return False
            from blocked.models import BlockedUser
            others = obj.participants.exclude(id=request.user.id)
            return BlockedUser.objects.filter(blocker=request.user, blocked__in=others).exists()
        except Exception:
            return False

    def get_last_message(self, obj):
        try:
            last_msg = obj.messages.last()
            if last_msg:
                return MessageSerializer(last_msg).data
        except Exception:
            pass
        return None
    
    def get_unread_count(self, obj):
        try:
            request = self.context.get('request')
            if not request or not request.user or not request.user.is_authenticated:
                return 0
            
            participant_info = obj.participant_info.filter(user=request.user).first()
            if not participant_info or not participant_info.last_read_at:
                return obj.messages.filter(read=False).exclude(sender=request.user).count()
            
            return obj.messages.filter(
                read=False,
                created_at__gt=participant_info.last_read_at
            ).exclude(sender=request.user).count()
        except Exception:
            return 0

class CreateConversationSerializer(serializers.Serializer):
    participant_id = serializers.IntegerField()
    initial_message = serializers.CharField(required=False, allow_blank=True)

class CreateMessageSerializer(serializers.ModelSerializer):
    reply_to = serializers.PrimaryKeyRelatedField(queryset=Message.objects.all(), required=False, allow_null=True)

    class Meta:
        model = Message
        fields = ['conversation', 'content', 'reply_to', 'is_important']
