from rest_framework import serializers
from django.conf import settings
from .models import Profil, Skill

class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ['id', 'name', 'category', 'level', 'created_at']
        read_only_fields = ['created_at']

class ProfilSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    full_name = serializers.CharField(source='user.full_name', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True, allow_blank=True)
    # Champs provenant de CustomUser (lecture seule)
    user_profession = serializers.CharField(source='user.profession', read_only=True, required=False, allow_blank=True)
    user_speciality = serializers.CharField(source='user.speciality', read_only=True, required=False, allow_blank=True)
    country = serializers.CharField(source='user.country', read_only=True)
    city = serializers.CharField(source='user.city', read_only=True)
    last_profession_update = serializers.DateTimeField(source='user.last_profession_update', read_only=True)
    date_joined = serializers.DateTimeField(source='user.date_joined', read_only=True)
    # Champs propres au modèle Profil (lecture/écriture)
    skills = SkillSerializer(many=True, read_only=True)
    photo_url = serializers.SerializerMethodField()
    banner_url = serializers.SerializerMethodField()
    photo = serializers.CharField(required=False, allow_blank=True)
    banner = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = Profil
        fields = ['id', 'user', 'username', 'full_name', 'email', 'user_profession', 'user_speciality', 'country', 'city', 'photo', 'photo_url', 'bio', 'location', 'website', 'profession', 'speciality', 'banner', 'banner_url', 'who_can_contact', 'is_online_visible', 'profile_visibility', 'two_factor_enabled', 'notif_email', 'notif_push', 'notif_in_app', 'notif_frequency', 'language', 'timezone', 'created_at', 'skills', 'last_profession_update', 'date_joined']
    
    def _signed_image_url(self, filename):
        """URL publique instantanée (0ms sans requête bloquante) d'une image du bucket Exile_images."""
        if not filename:
            return None
        clean = str(filename).strip()
        if clean.startswith('http://') or clean.startswith('https://') or clean.startswith('data:') or clean.startswith('blob:'):
            return clean
        clean_name = clean.lstrip('/')
        supabase_base = getattr(settings, 'SUPABASE_URL', 'https://rmbvwaemgiijitumhnys.supabase.co')
        return f"{supabase_base}/storage/v1/object/public/Exile_images/{clean_name}"

    def get_photo_url(self, obj):
        return self._signed_image_url(obj.photo)

    def get_banner_url(self, obj):
        return self._signed_image_url(obj.banner)
