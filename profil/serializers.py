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
    last_name_update = serializers.DateTimeField(source='user.last_name_update', read_only=True)
    date_joined = serializers.DateTimeField(source='user.date_joined', read_only=True)
    # Champs propres au modèle Profil (lecture/écriture)
    skills = SkillSerializer(many=True, read_only=True)
    photo_url = serializers.SerializerMethodField()
    banner_url = serializers.SerializerMethodField()
    photo = serializers.CharField(required=False, allow_blank=True)
    banner = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = Profil
        fields = ['id', 'user', 'username', 'full_name', 'email', 'user_profession', 'user_speciality', 'country', 'city', 'photo', 'photo_url', 'bio', 'location', 'website', 'profession', 'speciality', 'banner', 'banner_url', 'who_can_contact', 'is_online_visible', 'profile_visibility', 'two_factor_enabled', 'notif_email', 'notif_push', 'notif_in_app', 'notif_frequency', 'language', 'timezone', 'created_at', 'skills', 'last_profession_update', 'last_name_update', 'date_joined']
    
    def _signed_image_url(self, filename):
        """URL publique instantanée (0ms sans requête bloquante) d'une image (Supabase ou média local)."""
        if not filename:
            return None
        clean = str(filename).strip()
        if clean.startswith('http://') or clean.startswith('https://') or clean.startswith('data:') or clean.startswith('blob:'):
            return clean

        request = self.context.get('request')

        if clean.startswith('/media/'):
            if request:
                return request.build_absolute_uri(clean)
            return clean

        if clean.startswith('media/'):
            path = f"/{clean}"
            if request:
                return request.build_absolute_uri(path)
            return path

        clean_name = clean.lstrip('/')

        # 1. Vérifier d'abord si le fichier existe en local dans MEDIA_ROOT
        try:
            local_file = os.path.join(settings.MEDIA_ROOT, 'images', clean_name)
            if os.path.exists(local_file):
                local_path = f"/media/images/{clean_name}"
                if request:
                    return request.build_absolute_uri(local_path)
                return local_path
        except Exception:
            pass

        # 2. Si Supabase est activement configuré avec une clé valide
        if getattr(settings, 'SUPABASE_KEY', '') and getattr(settings, 'SUPABASE_URL', ''):
            supabase_base = settings.SUPABASE_URL.rstrip('/')
            return f"{supabase_base}/storage/v1/object/public/Exile_images/{clean_name}"

        # Fallback local media
        local_path = f"/media/images/{clean_name}"
        if request:
            return request.build_absolute_uri(local_path)
        return local_path

    def get_photo_url(self, obj):
        return self._signed_image_url(obj.photo)

    def get_banner_url(self, obj):
        return self._signed_image_url(obj.banner)
