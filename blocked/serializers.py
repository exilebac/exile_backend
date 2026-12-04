from rest_framework import serializers
from .models import BlockedUser
from users.models import CustomUser
from conversations.serializers import get_user_avatar_url

class BlockedUserSerializer(serializers.ModelSerializer):
    blocked_user = serializers.SerializerMethodField()
    blocked = serializers.SerializerMethodField()
    
    class Meta:
        model = BlockedUser
        fields = ['id', 'blocked', 'blocked_user', 'created_at']
        read_only_fields = ['blocker']
    
    def get_blocked(self, obj):
        return self.get_blocked_user(obj)
    
    def get_blocked_user(self, obj):
        user = obj.blocked
        avatar_url = get_user_avatar_url(user)
        photo = None
        try:
            if hasattr(user, 'profil') and user.profil and user.profil.photo:
                photo = str(user.profil.photo)
        except Exception:
            pass
        return {
            'id': user.id,
            'username': user.username,
            'full_name': user.get_full_name() or user.username,
            'photo': photo or avatar_url,
            'avatar_url': avatar_url or photo
        }

class BlockUserSerializer(serializers.Serializer):
    blocked_id = serializers.IntegerField(required=False)
    blocked_user = serializers.IntegerField(required=False)
    blocked = serializers.IntegerField(required=False)

