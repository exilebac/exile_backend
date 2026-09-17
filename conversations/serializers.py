from rest_framework import serializers
from .models import Conversation, Message, ConversationParticipant
from users.models import CustomUser

def get_user_avatar_url(user):
    try:
        profil = getattr(user, 'profil', None)
        if profil and profil.photo:
            photo = str(profil.photo).strip()
            if photo.startswith('http://') or photo.startswith('https://') or photo.startswith('data:'):
                return photo
            try:
                from API.services.supabase_service import supabase
                result = supabase.storage.from_("Exile_images").create_signed_url(photo, 86400)
                if isinstance(result, dict):
                    signed = result.get('signed_url') or result.get('signedUrl') or result.get('signedURL')
                    if signed:
                        return signed
                if isinstance(result, str) and result.startswith('http'):
                    return result
            except Exception:
                pass
            clean_name = photo.lstrip('/')
            return f"https://phjpbbcymhtppfkyoegk.supabase.co/storage/v1/object/public/Exile_images/{clean_name}"
    except Exception:
        pass
    return None

class UserSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    uuid = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = ['id', 'uuid', 'username', 'full_name', 'avatar_url']

    def get_uuid(self, obj):
        return str(obj.id)

    def get_avatar_url(self, obj):
        return get_user_avatar_url(obj)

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
    
    class Meta:
        model = Conversation
        fields = ['id', 'participants', 'messages', 'participant_info', 'is_pinned', 'is_archived', 'created_at', 'updated_at', 'last_message', 'unread_count']
    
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
