from rest_framework import serializers
from .models import Abonnement, Favoris
from accueil.serializers import VideoSerializer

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
        profil = getattr(obj.professionnel, 'profil', None)
        if profil:
            fn = f"{profil.first_name or ''} {profil.last_name or ''}".strip()
            if fn:
                return fn
        return obj.professionnel.get_full_name() or obj.professionnel.username

    def get_professionnel_avatar(self, obj):
        profil = getattr(obj.professionnel, 'profil', None)
        if profil and profil.photo:
            try:
                return profil.photo.url
            except:
                return str(profil.photo)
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

