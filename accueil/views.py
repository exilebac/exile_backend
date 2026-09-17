from datetime import timedelta
from django.utils import timezone
from django.db import transaction
from django.db.models import F, Q
from rest_framework.response import Response
from rest_framework import status
from rest_framework import viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.decorators import action, api_view, permission_classes
from .models import Video, VideoLike, VideoDislike, VideoView, VideoShare
from .serializers import VideoSerializer
from API.services.supabase_service import upload_file, upload_video

@api_view(['GET'])
@permission_classes([AllowAny])
def backend_status(request):
    """Endpoint pour vérifier le statut du backend"""
    return Response({
        "status": "Backend Django fonctionne",
        "version": "1.0.0"
    })

class VideoViewSet(viewsets.ModelViewSet):
    serializer_class = VideoSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'register_view', 'interactions']:
            return [AllowAny()]
        return [IsAuthenticated()]

    def get_queryset(self):
        if self.action != 'list':
            return Video.objects.select_related('owner').all()

        queryset = Video.objects.select_related('owner').filter(is_public=True)

        owner_id = self.request.query_params.get('owner')
        if owner_id:
            queryset = queryset.filter(owner_id=owner_id)

        search = self.request.query_params.get('search')
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(owner__username__icontains=search)
                | Q(owner__full_name__icontains=search)
            )

        return queryset.order_by('-created_at')

    def perform_destroy(self, instance):
        if instance.owner != self.request.user and not self.request.user.is_staff:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Seul le créateur propriétaire peut supprimer cette vidéo.")
        instance.delete()

    def perform_update(self, serializer):
        instance = self.get_object()
        if instance.owner != self.request.user and not self.request.user.is_staff:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Seul le créateur propriétaire peut modifier cette vidéo.")
        serializer.save()

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def my_videos(self, request):
        """Retourne les vidéos de l'utilisateur connecté"""
        videos = Video.objects.filter(owner=request.user).order_by('-created_at')
        serializer = self.get_serializer(videos, many=True)
        return Response(serializer.data)

    # ─────────────────────────────────────────────────────────────────────────
    # INTERACTIONS ATOMIQUES : LIKE, DISLIKE, FAVORITE, VIEW
    # ─────────────────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def like(self, request, pk=None):
        """
        Action atomique Like :
        - Si déjà liké : supprime le like (toggle off)
        - Si non liké : ajoute le like ET supprime tout dislike existant (mutuellement exclusif)
        - Retourne les compteurs officiels du backend
        """
        with transaction.atomic():
            video = Video.objects.select_for_update().filter(pk=pk).first()
            if not video:
                return Response({"error": "Vidéo introuvable."}, status=status.HTTP_404_NOT_FOUND)

            existing_like = VideoLike.objects.filter(user=request.user, video=video).first()
            if existing_like:
                existing_like.delete()
                is_liked = False
            else:
                VideoLike.objects.create(user=request.user, video=video)
                # Exclusion mutuelle : retirer le dislike s'il existe
                VideoDislike.objects.filter(user=request.user, video=video).delete()
                is_liked = True

            likes_count = VideoLike.objects.filter(video=video).count()
            dislikes_count = VideoDislike.objects.filter(video=video).count()

            try:
                from abonnement.models import Favoris
                is_favorite = Favoris.objects.filter(user=request.user, video=video).exists()
            except Exception:
                is_favorite = False

            return Response({
                "id": video.id,
                "likes_count": likes_count,
                "dislikes_count": dislikes_count,
                "views_count": video.views,
                "is_liked": is_liked,
                "is_disliked": False if is_liked else VideoDislike.objects.filter(user=request.user, video=video).exists(),
                "is_favorite": is_favorite
            })

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def dislike(self, request, pk=None):
        """
        Action atomique Dislike :
        - Si déjà disliké : supprime le dislike (toggle off)
        - Si non disliké : ajoute le dislike ET supprime tout like existant (mutuellement exclusif)
        - Retourne les compteurs officiels du backend
        """
        with transaction.atomic():
            video = Video.objects.select_for_update().filter(pk=pk).first()
            if not video:
                return Response({"error": "Vidéo introuvable."}, status=status.HTTP_404_NOT_FOUND)

            existing_dislike = VideoDislike.objects.filter(user=request.user, video=video).first()
            if existing_dislike:
                existing_dislike.delete()
                is_disliked = False
            else:
                VideoDislike.objects.create(user=request.user, video=video)
                # Exclusion mutuelle : retirer le like s'il existe
                VideoLike.objects.filter(user=request.user, video=video).delete()
                is_disliked = True

            likes_count = VideoLike.objects.filter(video=video).count()
            dislikes_count = VideoDislike.objects.filter(video=video).count()

            try:
                from abonnement.models import Favoris
                is_favorite = Favoris.objects.filter(user=request.user, video=video).exists()
            except Exception:
                is_favorite = False

            return Response({
                "id": video.id,
                "likes_count": likes_count,
                "dislikes_count": dislikes_count,
                "views_count": video.views,
                "is_liked": False if is_disliked else VideoLike.objects.filter(user=request.user, video=video).exists(),
                "is_disliked": is_disliked,
                "is_favorite": is_favorite
            })

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def favorite(self, request, pk=None):
        """
        Action atomique Favoris :
        - Bascule l'état favori de la vidéo avec UniqueConstraint
        """
        with transaction.atomic():
            video = Video.objects.select_for_update().filter(pk=pk).first()
            if not video:
                return Response({"error": "Vidéo introuvable."}, status=status.HTTP_404_NOT_FOUND)

            from abonnement.models import Favoris
            existing_fav = Favoris.objects.filter(user=request.user, video=video).first()
            if existing_fav:
                existing_fav.delete()
                is_favorite = False
            else:
                Favoris.objects.create(user=request.user, video=video)
                is_favorite = True

            fav_count = Favoris.objects.filter(video=video).count()

            return Response({
                "id": video.id,
                "is_favorite": is_favorite,
                "favorites_count": fav_count
            })

    @action(detail=True, methods=['post'], permission_classes=[AllowAny], url_path='view')
    def register_view(self, request, pk=None):
        """
        Incrémente le compteur de vues avec protection contre les doublons et les rafraîchissements abusifs.
        Fenêtre de cooldown : 1 vue max par utilisateur ou IP toutes les 10 minutes.
        """
        with transaction.atomic():
            video = Video.objects.select_for_update().filter(pk=pk).first()
            if not video:
                return Response(
                    {"error": "Vidéo introuvable."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            ip_addr = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or request.META.get('REMOTE_ADDR')
            session_key = request.session.session_key if hasattr(request, 'session') else None
            ten_minutes_ago = timezone.now() - timedelta(minutes=10)

            should_count = True
            if request.user and request.user.is_authenticated:
                has_view = VideoView.objects.filter(
                    video=video,
                    user=request.user
                ).exists()
                if has_view:
                    should_count = False
            else:
                twenty_four_hours_ago = timezone.now() - timedelta(hours=24)
                has_view = VideoView.objects.filter(
                    video=video,
                    ip_address=ip_addr,
                    created_at__gte=twenty_four_hours_ago
                ).exists()
                if has_view:
                    should_count = False

            if should_count:
                try:
                    VideoView.objects.create(
                        video=video,
                        user=request.user if request.user and request.user.is_authenticated else None,
                        ip_address=ip_addr,
                        session_key=session_key
                    )
                    Video.objects.filter(pk=pk).update(views=F('views') + 1)
                    video.refresh_from_db()
                except Exception:
                    pass

            return Response({
                "id": video.id,
                "views": video.views,
                "views_count": video.views
            })

    @action(detail=True, methods=['get'], permission_classes=[AllowAny], url_path='interactions')
    def interactions(self, request, pk=None):
        """Retourne l'état officiel en direct de toutes les interactions d'une vidéo"""
        video = Video.objects.filter(pk=pk).first()
        if not video:
            return Response({"error": "Vidéo introuvable."}, status=status.HTTP_404_NOT_FOUND)

        is_auth = request.user and request.user.is_authenticated
        is_liked = VideoLike.objects.filter(user=request.user, video=video).exists() if is_auth else False
        is_disliked = VideoDislike.objects.filter(user=request.user, video=video).exists() if is_auth else False

        try:
            from abonnement.models import Favoris, Abonnement
            is_favorite = Favoris.objects.filter(user=request.user, video=video).exists() if is_auth else False
            is_subscribed = Abonnement.objects.filter(user=request.user, professionnel=video.owner).exists() if is_auth and video.owner else False
            subscribers_count = Abonnement.objects.filter(professionnel=video.owner).count() if video.owner else 0
        except Exception:
            is_favorite = False
            is_subscribed = False
            subscribers_count = 0

        return Response({
            "id": video.id,
            "likes_count": VideoLike.objects.filter(video=video).count(),
            "dislikes_count": VideoDislike.objects.filter(video=video).count(),
            "views_count": video.views,
            "is_liked": is_liked,
            "is_disliked": is_disliked,
            "is_favorite": is_favorite,
            "is_subscribed": is_subscribed,
            "subscribers_count": subscribers_count
        })

    def create(self, request, *args, **kwargs):
        """
        Upload une vidéo vers Supabase puis crée
        l'enregistrement correspondant dans Django.
        """

        if not request.user or not request.user.is_authenticated:
            return Response(
                {
                    "error": "Utilisateur non authentifié."
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        video_file = request.FILES.get("file")

        if not video_file:
            return Response(
                {
                    "error": "Aucun fichier vidéo fourni."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            filename = (
                f"video_{request.user.id}_"
                f"{video_file.name}"
            )

            upload_result = upload_video(
                video_file,
                filename,
            )

            stored_filename = upload_result["filename"]

            if not stored_filename:
                raise ValueError("Le nom de fichier Supabase est vide")

            is_public_value = request.data.get(
                "is_public",
                "true",
            )

            if isinstance(is_public_value, bool):
                is_public = is_public_value
            else:
                is_public = str(
                    is_public_value
                ).lower() in (
                    "true",
                    "1",
                    "yes",
                )

            cover_file = (
                request.FILES.get("cover")
                or request.FILES.get("thumbnail")
            )

            stored_cover = None

            if cover_file:
                cover_result = upload_file(
                    cover_file,
                    f"cover_{request.user.id}_{cover_file.name}",
                )
                stored_cover = cover_result["filename"]

            video_title = request.data.get("title", "Vidéo sans titre")
            video_description = request.data.get("description", "")

            # Modération automatique via X-Vault (Mots-clés interdits & Mode strict)
            try:
                from API.views import SYSTEM_SETTINGS, check_banned_keywords
                is_banned, matched_kw = check_banned_keywords(f"{video_title} {video_description}")
                strict_mode = SYSTEM_SETTINGS.get("strictApprovalMode", False)
                
                # Si mot-clé banni ou mode d'approbation stricte activé, la vidéo est créée privée / en attente d'approbation
                if is_banned or strict_mode:
                    is_public = False
            except Exception as mod_err:
                print(f"[Moderation Warning] {mod_err}")

            video = Video.objects.create(
                owner=request.user,
                title=video_title,
                description=video_description,
                file=stored_filename,
                cover=stored_cover,
                is_public=is_public,
            )

            # Notifier automatiquement tous les abonnés ayant activé les notifications
            if is_public:
                try:
                    import uuid
                    import json
                    from abonnement.models import Abonnement
                    from API.models import ExileNotification
                    
                    subscribers = Abonnement.objects.filter(professionnel=request.user, notifications_enabled=True).select_related('user')
                    owner_name = request.user.get_full_name() or request.user.username
                    
                    notifs_to_create = []
                    for sub in subscribers:
                        notifs_to_create.append(
                            ExileNotification(
                                notif_id=f"notif_video_{video.id}_{sub.user.id}_{uuid.uuid4().hex[:6]}",
                                user_uuid=str(sub.user.id),
                                type="video_new",
                                title=f"Nouvelle vidéo de {owner_name}",
                                message=f"{owner_name} a publié : « {video.title} »",
                                action_button=json.dumps({"label": "Regarder", "actionUrl": f"/pro/video/{video.id}"}),
                                data_payload=json.dumps({"video_id": video.id, "author_id": request.user.id})
                            )
                        )
                    if notifs_to_create:
                        ExileNotification.objects.bulk_create(notifs_to_create)
                except Exception as notif_err:
                    print(f"[Subscriber Notification Warning] {notif_err}")

            serializer = self.get_serializer(video)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        except Exception as e:
            print(f"Erreur create VideoViewSet: {e}")
            return Response(
                {
                    "error": f"Erreur lors de l'upload: {str(e)}"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated], url_path='share')
    def share(self, request, pk=None):
        """
        Partager une vidéo — ajoute une entrée VideoShare pour l'utilisateur connecté.
        Quand utilisateur B partage une vidéo, elle apparaît dans le fil de tous les abonnés de B.
        """
        video = self.get_object()
        note = request.data.get('note', '').strip()

        share, created = VideoShare.objects.get_or_create(
            video=video,
            shared_by=request.user,
            defaults={'note': note}
        )

        shares_count = VideoShare.objects.filter(video=video).count()

        return Response({
            "shared": created,
            "already_shared": not created,
            "shares_count": shares_count,
            "video_id": video.id
        })

    @action(detail=True, methods=['delete'], permission_classes=[IsAuthenticated], url_path='unshare')
    def unshare(self, request, pk=None):
        """
        Annuler un partage — retire l'entrée VideoShare de l'utilisateur.
        """
        video = self.get_object()
        deleted, _ = VideoShare.objects.filter(video=video, shared_by=request.user).delete()
        shares_count = VideoShare.objects.filter(video=video).count()

        return Response({
            "unshared": deleted > 0,
            "shares_count": shares_count,
            "video_id": video.id
        })
