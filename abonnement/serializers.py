from rest_framework import serializers
from .models import Abonnement, Favoris, PaiementManuel
from accueil.serializers import VideoSerializer

class PaiementManuelSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    user_email = serializers.CharField(source='user.email', read_only=True)
    full_name = serializers.CharField(source='user.get_full_name', read_only=True)

    class Meta:
        model = PaiementManuel
        fields = [
            'id',
            'user',
            'username',
            'user_email',
            'full_name',
            'method',
            'recipient_name',
            'amount_htg',
            'amount_usd',
            'sender_phone',
            'transaction_id',
            'screenshot',
            'status',
            'delay_hours',
            'admin_notes',
            'created_at',
            'validated_at',
            'validated_by',
        ]
        read_only_fields = [
            'id', 'user', 'recipient_name', 'amount_htg', 'amount_usd',
            'status', 'delay_hours', 'created_at', 'validated_at', 'validated_by'
        ]


class AbonnementSerializer(serializers.ModelSerializer):
    professionnel_id = serializers.IntegerField(source='professionnel.id', read_only=True)
    professionnel_username = serializers.CharField(source='professionnel.username', read_only=True)
    professionnel_name = serializers.SerializerMethodField()
    professionnel_avatar = serializers.SerializerMethodField()
    professionnel_profession = serializers.SerializerMethodField()
    professionnel_speciality = serializers.SerializerMethodField()
    subscribers_count = serializers.SerializerMethodField()

    class Meta:
        model = Abonnement
        fields = [
            'id',
            'user',
            'professionnel',
            'professionnel_id',
            'professionnel_username',
            'professionnel_name',
            'professionnel_avatar',
            'professionnel_profession',
            'professionnel_speciality',
            'subscribers_count',
            'notifications_enabled',
            'is_vip',
            'vip_tier',
            'created_at'
        ]

    def get_professionnel_name(self, obj):
        # Profil model has no first_name/last_name — name is on the User model
        full_name = obj.professionnel.get_full_name()
        if full_name and full_name.strip():
            return full_name.strip()
        # Fallback: check if profil has a display name via username
        return (obj.professionnel.username or 'Professionnel').lstrip('@')

    def get_professionnel_avatar(self, obj):
        profil = getattr(obj.professionnel, 'profil', None)
        if profil and profil.photo:
            from .views import get_user_avatar_url
            request = self.context.get('request') if hasattr(self, 'context') else None
            return get_user_avatar_url(profil, request)
        return None

    def get_professionnel_profession(self, obj):
        profil = getattr(obj.professionnel, 'profil', None)
        return getattr(profil, 'profession', 'Professionnel') if profil else 'Professionnel'

    def get_professionnel_speciality(self, obj):
        profil = getattr(obj.professionnel, 'profil', None)
        return getattr(profil, 'specialite', '') if profil else ''

    def get_subscribers_count(self, obj):
        return Abonnement.objects.filter(professionnel=obj.professionnel).count()

class FavorisSerializer(serializers.ModelSerializer):
    video_details = serializers.SerializerMethodField()

    class Meta:
        model = Favoris
        fields = ['id', 'user', 'video', 'video_details', 'created_at']

    def get_video_details(self, obj):
        request = self.context.get('request')
        return VideoSerializer(obj.video, context={'request': request}).data

