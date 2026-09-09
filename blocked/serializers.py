from rest_framework import serializers
from .models import BlockedUser
from users.models import CustomUser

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
        photo = None
        try:
            if hasattr(user, 'profil') and user.profil and user.profil.photo:
                photo = user.profil.photo
        except Exception:
            pass
        return {
            'id': user.id,
            'username': user.username,
            'full_name': user.full_name,
            'photo': photo
        }

class BlockUserSerializer(serializers.Serializer):
    blocked_id = serializers.IntegerField()
