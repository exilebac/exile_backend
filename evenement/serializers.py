from rest_framework import serializers
from .models import Evenement, LiveMessage, EventRating, EventRegistration, EventTicket

class EventTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventTicket
        fields = ['id', 'evenement', 'name', 'description', 'price', 'quantity', 'sold', 'created_at']
        read_only_fields = ['id', 'evenement', 'created_at']


class EventRegistrationSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = EventRegistration
        fields = ['id', 'evenement', 'user', 'username', 'user_name', 'registered_at']
        read_only_fields = ['id', 'user', 'username', 'user_name', 'registered_at']

    def get_user_name(self, obj):
        if hasattr(obj.user, 'full_name') and obj.user.full_name:
            return obj.user.full_name
        return getattr(obj.user, 'username', 'Participant')


class EvenementSerializer(serializers.ModelSerializer):
    owner = serializers.CharField(source='owner.username', read_only=True)
    owner_id = serializers.IntegerField(source='owner.id', read_only=True)
    owner_username = serializers.CharField(source='owner.username', read_only=True)
    owner_name = serializers.SerializerMethodField()
    owner_avatar = serializers.SerializerMethodField()
    owner_profession = serializers.SerializerMethodField()
    ratings_count = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    recording_url = serializers.SerializerMethodField()
    cover = serializers.ImageField(required=False, allow_null=True)
    name = serializers.CharField(required=False, allow_blank=True)
    is_registered = serializers.SerializerMethodField()
    registrations_count = serializers.SerializerMethodField()
    tickets = EventTicketSerializer(many=True, read_only=True)

    class Meta:
        model = Evenement
        fields = '__all__'

    def validate(self, attrs):
        # Synchroniser name et title
        if not attrs.get('name') and attrs.get('title'):
            attrs['name'] = attrs['title']
        elif not attrs.get('title') and attrs.get('name'):
            attrs['title'] = attrs['name']
        
        # Normaliser le format
        if 'format' in attrs:
            fmt = str(attrs['format']).lower()
            if fmt in ['virtual', 'online']:
                attrs['format'] = 'online'
            elif fmt in ['in-person', 'presentiel']:
                attrs['format'] = 'presentiel'
            elif fmt == 'hybrid':
                attrs['format'] = 'hybrid'

        # Normaliser la catégorie
        if 'categorie' in attrs:
            cat = str(attrs['categorie']).lower()
            valid_cats = ['technology', 'tech', 'business', 'design', 'marketing', 'finance', 'health', 'law', 'education', 'autre', 'other']
            if cat not in valid_cats:
                attrs['categorie'] = 'autre'
            else:
                attrs['categorie'] = cat

        return attrs

    def get_owner_name(self, obj):
        if hasattr(obj.owner, 'full_name') and obj.owner.full_name:
            return obj.owner.full_name
        return getattr(obj.owner, 'username', 'Organisateur')

    def get_owner_avatar(self, obj):
        try:
            if hasattr(obj.owner, 'profil') and obj.owner.profil.photo:
                photo_val = obj.owner.profil.photo
                if hasattr(photo_val, 'url'):
                    return photo_val.url
                return str(photo_val)
        except Exception:
            pass
        return None

    def get_owner_profession(self, obj):
        try:
            if hasattr(obj.owner, 'profil') and obj.owner.profil.profession:
                return obj.owner.profil.profession
        except Exception:
            pass
        return None

    def get_ratings_count(self, obj):
        return obj.ratings.count()

    def get_average_rating(self, obj):
        ratings = obj.ratings.all()
        if not ratings.exists():
            return 5.0
        return round(sum(r.score for r in ratings) / ratings.count(), 1)

    def get_recording_url(self, obj):
        if obj.recording_file:
            try:
                return obj.recording_file.url
            except Exception:
                pass
        return obj.replay_url

    def get_is_registered(self, obj):
        request = self.context.get('request')
        if request and request.user and request.user.is_authenticated:
            return obj.registrations.filter(user=request.user).exists()
        return False

    def get_registrations_count(self, obj):
        return obj.registrations.count()


class LiveMessageSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source='user.id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    user_name = serializers.SerializerMethodField()
    user_avatar = serializers.SerializerMethodField()

    class Meta:
        model = LiveMessage
        fields = ['id', 'evenement', 'user_id', 'username', 'user_name', 'user_avatar', 'text', 'is_host', 'is_speaker', 'created_at']
        read_only_fields = ['id', 'user_id', 'username', 'user_name', 'user_avatar', 'created_at']

    def get_user_name(self, obj):
        if hasattr(obj.user, 'full_name') and obj.user.full_name:
            return obj.user.full_name
        return getattr(obj.user, 'username', 'Utilisateur')

    def get_user_avatar(self, obj):
        try:
            if hasattr(obj.user, 'profil') and obj.user.profil.photo:
                return obj.user.profil.photo.url
        except Exception:
            pass
        return None


class EventRatingSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = EventRating
        fields = ['id', 'evenement', 'user', 'username', 'score', 'feedback', 'created_at']
        read_only_fields = ['id', 'user', 'username', 'created_at']

