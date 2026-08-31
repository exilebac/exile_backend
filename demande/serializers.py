from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Demande
from conversations.models import Conversation, Message

User = get_user_model()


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


class DemandeSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    receiver = serializers.SerializerMethodField()
    sender_id = serializers.IntegerField(source='sender.id', read_only=True)
    receiver_id = serializers.IntegerField(source='receiver.id', read_only=True)
    receiver_username = serializers.CharField(write_only=True, required=True)
    conversation_id = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()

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
            if obj.status in ['accepte', 'accepted']:
                conv = Conversation.objects.filter(participants=obj.sender).filter(participants=obj.receiver).first()
                if conv:
                    return conv.id
        except Exception:
            pass
        return None

    def get_last_message(self, obj):
        try:
            if obj.status in ['accepte', 'accepted']:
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
        except Exception:
            pass
        return None

    class Meta:
        model = Demande
        fields = [
            'id', 'sender', 'receiver', 'sender_id', 'receiver_id',
            'receiver_username', 'message', 'status', 'created_at',
            'conversation_id', 'last_message'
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

        demande = Demande.objects.create(
            sender=sender,
            receiver=receiver,
            message=validated_data['message'],
            status='envoye'
        )
        return demande
