import mimetypes
import os

from rest_framework import serializers
from django.conf import settings

from .models import Video, VideoLike, VideoDislike


class VideoSerializer(serializers.ModelSerializer):

    # ---------------------------------------------------------
    # Propriétaire - Séparation lecture/écriture
    # ---------------------------------------------------------

    owner = serializers.PrimaryKeyRelatedField(
        read_only=True  # Lecture seule
    )

    uuid = serializers.SerializerMethodField()
    owner_uuid = serializers.SerializerMethodField()

    owner_username = serializers.CharField(
        source="owner.username",
        read_only=True,
    )

    owner_full_name = serializers.SerializerMethodField()

    owner_avatar = serializers.SerializerMethodField()

    owner_profession = serializers.SerializerMethodField()

    # Champ interne pour l'écriture de l'ID
    owner_id = serializers.IntegerField(write_only=True, required=False)

    # ---------------------------------------------------------
    # URL vidéo
    # ---------------------------------------------------------

    file_url = serializers.SerializerMethodField()

    # ---------------------------------------------------------
    # URL couverture
    # ---------------------------------------------------------

    cover_url = serializers.SerializerMethodField()

    # ---------------------------------------------------------
    # Disponibilité vidéo
    # ---------------------------------------------------------

    video_available = serializers.SerializerMethodField()

    # ---------------------------------------------------------
    # Type MIME déduit de l'extension du fichier stocké
    # ---------------------------------------------------------

    mime_type = serializers.SerializerMethodField()

    # Compteurs et états d'interaction officiels du Backend
    views_count = serializers.IntegerField(source='views', read_only=True)
    likes_count = serializers.SerializerMethodField()
    dislikes_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()
    is_disliked = serializers.SerializerMethodField()
    is_favorite = serializers.SerializerMethodField()
    subscribers_count = serializers.SerializerMethodField()
    is_subscribed = serializers.SerializerMethodField()

    class Meta:

        model = Video

        fields = [
            "id",
            "uuid",
            "title",
            "description",
            "owner",
            "owner_uuid",
            "owner_username",
            "owner_full_name",
            "owner_profession",
            "owner_avatar",
            "owner_id",
            "file",
            "file_url",
            "cover",
            "cover_url",
            "mime_type",
            "created_at",
            "is_public",
            "views",
            "views_count",
            "likes_count",
            "dislikes_count",
            "is_liked",
            "is_disliked",
            "is_favorite",
            "subscribers_count",
            "is_subscribed",
            "video_available",
            "allow_comments",
        ]

        read_only_fields = [
            "id",
            "uuid",
            "owner",
            "owner_uuid",
            "owner_username",
            "owner_full_name",
            "owner_profession",
            "owner_avatar",
            "file_url",
            "cover_url",
            "mime_type",
            "created_at",
            "views",
            "views_count",
            "likes_count",
            "dislikes_count",
            "is_liked",
            "is_disliked",
            "is_favorite",
            "subscribers_count",
            "is_subscribed",
        ]

    def create(self, validated_data):
        owner_id = validated_data.pop('owner_id', None)
        if owner_id:
            validated_data['owner_id'] = owner_id
        return super().create(validated_data)

    def get_uuid(self, obj):
        return str(obj.id)

    def get_owner_uuid(self, obj):
        return str(obj.owner.id) if obj.owner else None

    def get_likes_count(self, obj):
        return obj.likes_set.count()

    def get_dislikes_count(self, obj):
        return obj.dislikes_set.count()

    def get_is_liked(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        return obj.likes_set.filter(user=request.user).exists()

    def get_is_disliked(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        return obj.dislikes_set.filter(user=request.user).exists()

    def get_is_favorite(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        try:
            from abonnement.models import Favoris
            return Favoris.objects.filter(user=request.user, video=obj).exists()
        except Exception:
            return False

    def get_subscribers_count(self, obj):
        if not obj.owner:
            return 0
        try:
            from abonnement.models import Abonnement
            return Abonnement.objects.filter(professionnel=obj.owner).count()
        except Exception:
            return 0

    def get_is_subscribed(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated or not obj.owner:
            return False
        try:
            from abonnement.models import Abonnement
            return Abonnement.objects.filter(user=request.user, professionnel=obj.owner).exists()
        except Exception:
            return False

    # =========================================================
    # MEDIA URLS (0ms Génération directe sans blocage réseau)
    # =========================================================

    def _storage_url(self, bucket: str, filename: str) -> str | None:
        if not filename:
            return None
        clean = str(filename).strip()
        if clean.startswith("http://") or clean.startswith("https://") or clean.startswith("data:") or clean.startswith("blob:"):
            return clean

        request = self.context.get('request')

        if clean.startswith("/media/"):
            if request:
                return request.build_absolute_uri(clean)
            return clean

        if clean.startswith("media/"):
            path = f"/{clean}"
            if request:
                return request.build_absolute_uri(path)
            return path

        clean_name = clean.lstrip("/")

        # Si Supabase est activement configuré avec une clé valide
        if getattr(settings, "SUPABASE_KEY", "") and getattr(settings, "SUPABASE_URL", ""):
            supabase_base = settings.SUPABASE_URL.rstrip("/")
            return f"{supabase_base}/storage/v1/object/public/{bucket}/{clean_name}"

        # Fallback local media Django
        media_subdir = "videos" if bucket == "Exile_videos" else "images"
        local_path = f"/media/{media_subdir}/{clean_name}"
        if request:
            return request.build_absolute_uri(local_path)
        return local_path

    def get_owner_full_name(self, obj):
        """Nom réel de l'auteur, avec repli sur le username."""
        owner = obj.owner
        if not owner:
            return None
        return (
            getattr(owner, "full_name", "")
            or owner.get_full_name()
            or owner.username
        )

    def get_owner_avatar(self, obj):
        """URL directe de la photo de profil (0ms)."""
        owner = obj.owner
        profil = getattr(owner, "profil", None)
        if profil is None:
            from profil.models import Profil
            profil = Profil.objects.filter(user=owner).first()

        if not profil or not profil.photo:
            return None

        return self._storage_url("Exile_images", profil.photo)

    def get_owner_profession(self, obj):
        """Profession réelle de l'auteur depuis son profil."""
        owner = obj.owner
        if not owner:
            return None
        try:
            from profil.models import Profil
            profil = Profil.objects.filter(user=owner).first()
            if profil and profil.profession:
                return profil.profession
        except Exception:
            pass
        return None

    def get_mime_type(self, obj):
        """Type MIME déduit de l'extension, utile au lecteur vidéo."""
        if not obj.file:
            return None
        extension = os.path.splitext(obj.file)[1].lower()
        if extension == ".mov":
            return "video/mp4"
        guessed, _ = mimetypes.guess_type(obj.file)
        return guessed or "video/mp4"

    def get_file_url(self, obj):
        if not obj.file:
            return None
        return self._storage_url("Exile_videos", obj.file)

    def get_cover_url(self, obj):
        if not obj.cover:
            return None
        return self._storage_url("Exile_images", obj.cover)

    def get_video_available(self, obj):
        return bool(obj.file)
