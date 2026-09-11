import json
import urllib.request
import urllib.error
from django.conf import settings
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db import transaction
from django.contrib.auth import get_user_model
from .models import Abonnement, Favoris
from .serializers import AbonnementSerializer, FavorisSerializer
from accueil.models import Video
from accueil.serializers import VideoSerializer
from profil.models import Profil

User = get_user_model()

class AbonnementViewSet(viewsets.ModelViewSet):
    serializer_class = AbonnementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return Abonnement.objects.filter(user=user).select_related('professionnel', 'professionnel__profil')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=False, methods=['post'], url_path='toggle')
    def toggle(self, request):
        """
        Bascule atomique d'abonnement à un professionnel avec protection anti-doublon.
        """
        professionnel_id = request.data.get('professionnel_id') or request.data.get('user_id') or request.data.get('target_user_id')
        if not professionnel_id:
            return Response({"error": "Identifiant du professionnel requis."}, status=status.HTTP_400_BAD_REQUEST)

        target_user = User.objects.filter(pk=professionnel_id).first()
        if not target_user:
            return Response({"error": "Professionnel introuvable."}, status=status.HTTP_404_NOT_FOUND)

        if target_user == request.user:
            return Response({"error": "Vous ne pouvez pas vous abonner à vous-même."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            sub = Abonnement.objects.filter(user=request.user, professionnel=target_user).first()
            if sub:
                sub.delete()
                is_subscribed = False
            else:
                Abonnement.objects.create(user=request.user, professionnel=target_user)
                is_subscribed = True

            subscribers_count = Abonnement.objects.filter(professionnel=target_user).count()

        return Response({
            "is_subscribed": is_subscribed,
            "subscribers_count": subscribers_count,
            "professionnel_id": target_user.id
        })

    @action(detail=False, methods=['post'], url_path='toggle_notifications')
    def toggle_notifications(self, request):
        """
        Active ou désactive les notifications pour un professionnel abonné.
        """
        professionnel_id = request.data.get('professionnel_id') or request.data.get('user_id')
        if not professionnel_id:
            return Response({"error": "Identifiant du professionnel requis."}, status=status.HTTP_400_BAD_REQUEST)

        sub = Abonnement.objects.filter(user=request.user, professionnel_id=professionnel_id).first()
        if not sub:
            return Response({"error": "Vous n'êtes pas abonné à ce professionnel."}, status=status.HTTP_404_NOT_FOUND)

        sub.notifications_enabled = not sub.notifications_enabled
        sub.save(update_fields=['notifications_enabled'])

        return Response({
            "notifications_enabled": sub.notifications_enabled,
            "professionnel_id": int(professionnel_id)
        })

    @action(detail=False, methods=['post'], url_path='toggle_vip')
    def toggle_vip(self, request):
        """
        Abonnement VIP / soutien exclusif pour un professionnel.
        """
        professionnel_id = request.data.get('professionnel_id')
        vip_tier = request.data.get('vip_tier', 'VIP Member')
        if not professionnel_id:
            return Response({"error": "Identifiant du professionnel requis."}, status=status.HTTP_400_BAD_REQUEST)

        sub, created = Abonnement.objects.get_or_create(user=request.user, professionnel_id=professionnel_id)
        sub.is_vip = not sub.is_vip
        if sub.is_vip:
            sub.vip_tier = vip_tier
        else:
            sub.vip_tier = ''
        sub.save(update_fields=['is_vip', 'vip_tier'])

        return Response({
            "is_vip": sub.is_vip,
            "vip_tier": sub.vip_tier,
            "professionnel_id": int(professionnel_id)
        })

    @action(detail=False, methods=['get'], url_path='stats')
    def stats(self, request):
        """
        Retourne le nombre d'abonnés (moun ki swiv ou) et le nombre d'abonnements (moun ou swiv).
        """
        following_count = Abonnement.objects.filter(user=request.user).count()
        subscribers_count = Abonnement.objects.filter(professionnel=request.user).count()
        return Response({
            "following_count": following_count,
            "subscribers_count": subscribers_count
        })

    @action(detail=False, methods=['get'], url_path='subscribers')
    def subscribers(self, request):
        """
        Retourne la liste détaillée des abonnés de l'utilisateur connecté.
        """
        subs = Abonnement.objects.filter(professionnel=request.user).select_related('user', 'user__profil')
        data = []
        for s in subs:
            p = getattr(s.user, 'profil', None)
            data.append({
                "id": s.user.id,
                "username": s.user.username,
                "name": f"{p.first_name or ''} {p.last_name or ''}".strip() if p else s.user.get_full_name() or s.user.username,
                "avatar": p.photo.url if (p and p.photo) else None,
                "profession": getattr(p, 'profession', 'Membre') if p else 'Membre',
                "subscribed_at": s.created_at
            })
        return Response({
            'count': len(data),
            'results': data
        })

    @action(detail=False, methods=['get'], url_path='suggestions')
    def suggestions(self, request):
        """
        Suggère des professionnels populaires à suivre si l'utilisateur en a peu ou cherche à découvrir.
        """
        try:
            user_abonnements = Abonnement.objects.filter(user=request.user).values_list('professionnel_id', flat=True)
            suggested_users = User.objects.exclude(id=request.user.id).exclude(id__in=user_abonnements)[:8]
            data = []
            for u in suggested_users:
                p = getattr(u, 'profil', None)
                subs_cnt = Abonnement.objects.filter(professionnel=u).count()
                videos_cnt = Video.objects.filter(owner=u, is_public=True).count()
                avatar_url = None
                if p and getattr(p, 'photo', None):
                    try:
                        avatar_url = p.photo.url
                    except Exception:
                        avatar_url = None
                data.append({
                    "id": u.id,
                    "username": u.username,
                    "name": f"{getattr(p, 'first_name', '') or ''} {getattr(p, 'last_name', '') or ''}".strip() if p else u.get_full_name() or u.username,
                    "avatar": avatar_url,
                    "profession": getattr(p, 'profession', 'Professionnel') if p else 'Professionnel',
                    "speciality": getattr(p, 'specialite', '') if p else '',
                    "subscribers_count": subs_cnt,
                    "videos_count": videos_cnt
                })
            return Response(data)
        except Exception as e:
            return Response([], status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def initier_paiement(self, request):
        """
        Inisye yon peman $20 sou PGecom Sandbox PG Pay (/pgpay/token)
        pou MonCash, Natcash ak Kat Kredi.
        """
        user = request.user
        montant = request.data.get('montant', 20.00)
        id_koman = request.data.get('id_koman') or f"PREMIUM_{user.id}_{int(timezone.now().timestamp())}"
        email = request.data.get('email') or user.email

        if not email:
            return Response(
                {"error": "Yon adrès imel valab obligatwa pou inisye peman an."},
                status=status.HTTP_400_BAD_REQUEST
            )

        frontend_url = getattr(settings, 'FRONTEND_URL', 'https://exoe.vercel.app').rstrip('/')
        success_url = f"{frontend_url}/pro/settings?payment=success&order_id={id_koman}"
        error_url = f"{frontend_url}/pro/settings?payment=cancelled"
        backend_host = getattr(settings, 'BACKEND_WEBHOOK_URL', '').rstrip('/') or f"{request.scheme}://{request.get_host()}"
        callback_url = f"{backend_host}/api/v1/abonnement/abonnements/pgecom_webhook/"

        pgecom_payload = {
            "amount": float(montant),
            "currency": "USD",
            "orderId": str(id_koman),
            "customerEmail": email,
            "customerName": user.get_full_name() or user.username,
            "description": "Abonnement EXILE PRO Premium ($20/mois)",
            "successUrl": success_url,
            "errorUrl": error_url,
            "cancelUrl": error_url,
            "callbackUrl": callback_url,
            "customData": {
                "user_id": user.id,
                "plan": "PRO_PREMIUM"
            }
        }

        secret_key = getattr(settings, 'PGECOM_SECRET_KEY', '')
        headers = {
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

        try:
            req_data = json.dumps(pgecom_payload).encode('utf-8')
            base_url = getattr(settings, 'PGECOM_BASE_URL', 'https://sandbox.pgecom.com/api/v1').rstrip('/')
            if not 'sandbox' in base_url and 'pgecom.com' in base_url:
                base_url = "https://sandbox.pgecom.com/api/v1"
            
            target_url = f"{base_url}/pgpay/token"

            http_req = urllib.request.Request(
                target_url,
                data=req_data,
                headers=headers,
                method='POST'
            )

            status_code = 200
            response_body = ""
            try:
                with urllib.request.urlopen(http_req, timeout=25) as resp:
                    status_code = resp.getcode()
                    response_body = resp.read().decode('utf-8')
            except urllib.error.HTTPError as http_err:
                status_code = http_err.code
                response_body = http_err.read().decode('utf-8')
            except urllib.error.URLError as url_err:
                return Response({
                    "success": False,
                    "error": f"Enposib pou kontakte PGecom Sandbox: {str(url_err.reason)}"
                }, status=status.HTTP_400_BAD_REQUEST)

            # Analize repons JSON lan
            try:
                res_data = json.loads(response_body)
            except Exception:
                res_data = {"raw_response": response_body[:500]}

            if status_code in [200, 201] and isinstance(res_data, dict):
                token = (
                    res_data.get("token")
                    or res_data.get("data", {}).get("token")
                    or res_data.get("pgpay_token")
                )
                
                payment_url = (
                    res_data.get("payment_url")
                    or res_data.get("checkout_url")
                    or res_data.get("redirect_url")
                    or res_data.get("data", {}).get("payment_url")
                    or res_data.get("data", {}).get("checkout_url")
                    or res_data.get("url")
                )

                if not payment_url and token:
                    payment_url = f"https://sandbox.pgecom.com/pgpay/checkout/{token}"

                if payment_url:
                    return Response({
                        "success": True,
                        "payment_url": payment_url,
                        "token": token,
                        "order_id": id_koman,
                        "message": "Peman inisye avèk siksè sou PGecom Sandbox."
                    }, status=status.HTTP_200_OK)

            error_msg = "Erè pandan inisyasyon peman an sou PGecom Sandbox."
            if isinstance(res_data, dict):
                error_msg = (
                    res_data.get("message")
                    or res_data.get("error")
                    or res_data.get("msg")
                    or error_msg
                )

            return Response({
                "success": False,
                "error": error_msg,
                "status_code": status_code,
                "details": res_data
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response({
                "success": False,
                "error": f"Erè entèn: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'], permission_classes=[permissions.AllowAny], authentication_classes=[])
    def pgecom_webhook(self, request):
        """
        Webhook PGecom rele an background pou konfime peman MonCash / Natcash / Kat.
        authentication_classes=[] retire nèt tès sesyon ak CSRF pou endpoint sa a.
        """
        payload = request.data
        payment_status = payload.get("status")
        custom_data = payload.get("custom_data", {})
        user_id = custom_data.get("user_id") or payload.get("user_id")

        if payment_status in ["success", "completed", "paid"]:
            with transaction.atomic():
                target_user = User.objects.filter(pk=user_id).first() if user_id else None
                if target_user:
                    profil = getattr(target_user, 'profil', None)
                    if profil:
                        profil.is_pro = True
                        profil.plan = "PRO_20"
                        profil.save(update_fields=['is_pro', 'plan'])

                    try:
                        from API.models import ExileNotification
                        import uuid
                        ExileNotification.objects.create(
                            notif_id=f"notif_premium_{target_user.id}_{uuid.uuid4().hex[:6]}",
                            user_uuid=str(target_user.id),
                            type="premium_activated",
                            title="⭐ Felisitasyon ! Kont Premium ou aktive",
                            message="Peman $20 ou a valide avèk siksè. Ou gen aksè a tout avantaj EXILE PRO kounye a !",
                            action_button=json.dumps({"label": "Wè paramèt yo", "actionUrl": "/pro/settings"})
                        )
                    except Exception as e:
                        print(f"[Webhook Notification Warning] {e}")

            return Response({"status": "received", "message": "Peman valide ak siksè"}, status=status.HTTP_200_OK)

        return Response({"status": "ignored", "message": "Tranzaksyon pa valide oswa anile"}, status=status.HTTP_200_OK)



class FavorisViewSet(viewsets.ModelViewSet):
    serializer_class = FavorisSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Favoris.objects.filter(user=self.request.user).select_related('video', 'video__owner', 'video__owner__profil').order_by('-created_at')

    @action(detail=False, methods=['post'], url_path='toggle')
    def toggle(self, request):
        """
        Bascule atomique d'une vidéo en favori.
        """
        video_id = request.data.get('video_id')
        if not video_id:
            return Response({"error": "video_id requis."}, status=status.HTTP_400_BAD_REQUEST)

        video = Video.objects.filter(pk=video_id).first()
        if not video:
            return Response({"error": "Vidéo introuvable."}, status=status.HTTP_404_NOT_FOUND)

        fav = Favoris.objects.filter(user=request.user, video=video).first()
        if fav:
            fav.delete()
            is_favorite = False
        else:
            Favoris.objects.create(user=request.user, video=video)
            is_favorite = True

        return Response({
            "is_favorite": is_favorite,
            "video_id": video.id
        })


class FeedViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['get'])
    def tous(self, request):
        """
        Retourne le fil réel complet des vidéos publiées par les professionnels auxquels l'utilisateur est abonné.
        Prend en charge le filtrage par profession / catégorie.
        """
        user = request.user
        professionnel_ids = list(Abonnement.objects.filter(user=user).values_list('professionnel_id', flat=True))
        
        category = request.query_params.get('category', '').strip()
        profession = request.query_params.get('profession', '').strip()
        creator_id = request.query_params.get('creator_id', '').strip()

        queryset = Video.objects.filter(owner_id__in=professionnel_ids, is_public=True).select_related('owner', 'owner__profil').order_by('-created_at')

        if creator_id and creator_id != 'all':
            queryset = queryset.filter(owner_id=creator_id)

        if category and category != 'all':
            queryset = queryset.filter(category__iexact=category)

        if profession and profession != 'all':
            queryset = queryset.filter(owner__profil__profession__icontains=profession)

        serializer = VideoSerializer(queryset, many=True, context={'request': request})
        return Response({
            "count": queryset.count(),
            "results": serializer.data
        })

