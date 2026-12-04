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
from .models import Abonnement, Favoris, PaiementManuel
from .serializers import AbonnementSerializer, FavorisSerializer, PaiementManuelSerializer
from accueil.models import Video, VideoShare
from accueil.serializers import VideoSerializer
from profil.models import Profil

User = get_user_model()

def get_user_avatar_url(profil, request=None):
    if not profil or not getattr(profil, 'photo', None):
        return None
    raw = str(profil.photo).strip()
    if not raw:
        return None
    if raw.startswith('http://') or raw.startswith('https://'):
        return raw
    # Vérifier d'abord si le fichier existe localement dans MEDIA_ROOT/images
    media_root = getattr(settings, 'MEDIA_ROOT', '')
    if media_root:
        import os
        filename = raw.lstrip('/')
        if filename.startswith('images/'):
            filename = filename.replace('images/', '', 1)
        local_path = os.path.join(media_root, 'images', filename)
        if os.path.exists(local_path):
            if request:
                return request.build_absolute_uri(f"/media/images/{filename}")
            return f"/media/images/{filename}"
    supabase_url = getattr(settings, 'SUPABASE_URL', '')
    if supabase_url:
        return f"{supabase_url.rstrip('/')}/storage/v1/object/public/Exile_images/{raw.lstrip('/')}"
    if request:
        return request.build_absolute_uri(f"/media/images/{raw.lstrip('/')}")
    return f"/media/images/{raw.lstrip('/')}"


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
        Retourne la liste détaillée des abonnés de l'utilisateur connecté depuis la base de données.
        """
        subs = Abonnement.objects.filter(professionnel=request.user).select_related('user', 'user__profil')
        data = []
        for s in subs:
            p = getattr(s.user, 'profil', None)
            avatar_url = get_user_avatar_url(p, request)
            data.append({
                "id": s.user.id,
                "username": s.user.username,
                "name": s.user.get_full_name() or s.user.username,
                "avatar": avatar_url,
                "profession": getattr(p, 'profession', 'Membre') or 'Membre',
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
                avatar_url = get_user_avatar_url(p, request)
                data.append({
                    "id": u.id,
                    "username": u.username,
                    "name": (u.get_full_name() or u.username).lstrip('@'),
                    "avatar": avatar_url,
                    "profession": getattr(p, 'profession', 'Professionnel') if p else 'Professionnel',
                    "speciality": getattr(p, 'speciality', '') if p else '',
                    "subscribers_count": subs_cnt,
                    "videos_count": videos_cnt
                })
            return Response(data)
        except Exception as e:
            import traceback
            traceback.print_exc()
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

        # Si itilizatè a nan mòd tès (sandbox) oswa si machann nan pa mete yon ID espesifik
        sandbox_merchant_id = getattr(settings, 'PGECOM_MERCHANT_ID', '5f56dfa3-a415-4818-8275-44fc63ece3fd')
        if sandbox_merchant_id == '8ccddab1-3175-405f-9878-ee5fae1562a8':
            # 8ccddab1... se pou pwodiksyon sou pgecom.com. Sou sandbox, sèvi ak machann tès dokimante a
            sandbox_merchant_id = '5f56dfa3-a415-4818-8275-44fc63ece3fd'

        first_name = getattr(user, 'first_name', '') or user.username
        last_name = getattr(user, 'last_name', '') or 'Exile'

        pgecom_payload = {
            "amount": float(montant),
            "userID": sandbox_merchant_id,
            "customerEmail": email,
            "customerFirstName": first_name,
            "customerLastName": last_name,
            "successUrl": success_url,
            "errorUrl": error_url,
            "paymentMethods": ["moncash", "natcash", "card", "pgpay"]
        }

        try:
            req_data = json.dumps(pgecom_payload).encode('utf-8')
            target_url = "https://sandbox.pgecom.com/api/pgpay/token"

            http_req = urllib.request.Request(
                target_url,
                data=req_data,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                },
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
                payment_url = (
                    res_data.get("redirectUrl")
                    or res_data.get("payment_url")
                    or res_data.get("checkout_url")
                    or res_data.get("url")
                    or res_data.get("metadata", {}).get("returnUrl")
                )
                token = res_data.get("token") or res_data.get("metadata", {}).get("token")

                if not payment_url and token:
                    payment_url = f"https://sandbox.pgecom.com/payment/pgpay/{token}?merchantName=PGecom&amount={montant}"

                if payment_url:
                    return Response({
                        "success": True,
                        "payment_url": payment_url,
                        "redirectUrl": payment_url,
                        "token": token,
                        "order_id": res_data.get("orderId") or id_koman,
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

    # ─────────────────────────────────────────────────────────────────────────
    # PEMAN MANYÈL NATCASH (MODÈL SAFASIL) - DELÈ 4 ÈDTAN - EXILE PLATEFORME
    # ─────────────────────────────────────────────────────────────────────────

    @action(detail=False, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def soumettre_natcash(self, request):
        """
        Soumèt yon transfè manyèl Natcash pou kont Premium EXILE PLATEFORME.
        Delè validasyon : 4 èdtan maksimòm.
        """
        user = request.user
        sender_phone = (request.data.get('sender_phone') or '').strip()
        transaction_id = (request.data.get('transaction_id') or '').strip().upper()
        screenshot = request.data.get('screenshot') or ''

        # Tcheke si itilizatè a verifye kont li (dat nesans ak pwofesyon ranpli nan baz done a)
        is_verified = bool(getattr(user, 'birth_date', None) and getattr(user, 'profession', None))
        if not is_verified:
            return Response({
                "success": False,
                "error": "Kont ou poko verifye. Tanpri verifye pwofil ou (dat nesans ak pwofesyon) anvan ou ka souskri nan yon plan Premium.",
                "requires_verification": True
            }, status=status.HTTP_403_FORBIDDEN)

        if not sender_phone:
            return Response({
                "success": False,
                "error": "Nimewo telefòn ki voye transfè Natcash la obligatwa."
            }, status=status.HTTP_400_BAD_REQUEST)

        if not transaction_id:
            return Response({
                "success": False,
                "error": "ID Tranzaksyon Natcash la (kòd nan SMS la) obligatwa."
            }, status=status.HTTP_400_BAD_REQUEST)

        # Tcheke si kòd sa te soumèt deja
        existing = PaiementManuel.objects.filter(transaction_id=transaction_id).first()
        if existing:
            return Response({
                "success": False,
                "error": f"Kòd tranzaksyon Natcash '{transaction_id}' la te soumèt deja sou platfòm nan."
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            paiement = PaiementManuel.objects.create(
                user=user,
                method='natcash',
                recipient_name='EXILE PLATEFORME',
                amount_htg=2895.00,
                amount_usd=20.00,
                sender_phone=sender_phone,
                transaction_id=transaction_id,
                screenshot=screenshot,
                status='pending',
                delay_hours=4
            )

            # Notifikasyon konfimasyon
            try:
                from API.models import ExileNotification
                import uuid
                ExileNotification.objects.create(
                    notif_id=f"notif_natcash_{user.id}_{uuid.uuid4().hex[:6]}",
                    user_uuid=str(user.id),
                    type="payment_pending",
                    title="📱 Peman Natcash anrejistre",
                    message=f"Nou byen resevwa tranzaksyon Natcash ou a (ID: {transaction_id}). Ekip EXILE PLATEFORME ap valide l nan yon delè 4 èdtan de tan maksimòm.",
                    action_button=json.dumps({"label": "Wè paramèt yo", "actionUrl": "/pro/settings"})
                )
            except Exception as e:
                print(f"[Natcash Notification Warning] {e}")

            serializer = PaiementManuelSerializer(paiement, context={'request': request})
            return Response({
                "success": True,
                "message": "Peman Natcash ou a anrejistre avèk siksè. Validasyon ap fèt nan yon delè 4 èdtan maksimòm.",
                "data": serializer.data
            }, status=status.HTTP_201_CREATED)

        except Exception as e:
            return Response({
                "success": False,
                "error": f"Erè pandan anrejistreman peman an: {str(e)}"
            }, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def mon_statut_natcash(self, request):
        """
        Retounen tout peman manyèl itilizatè a (an atant ak valide).
        """
        paiements = PaiementManuel.objects.filter(user=request.user)
        serializer = PaiementManuelSerializer(paiements, many=True, context={'request': request})
        return Response({
            "success": True,
            "data": serializer.data
        })

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAdminUser])
    def liste_paiements_manuels(self, request):
        """
        Lis tout peman manyèl yo pou administrasyon (X-Vault / Admin).
        """
        paiements = PaiementManuel.objects.all()
        serializer = PaiementManuelSerializer(paiements, many=True, context={'request': request})
        return Response({
            "success": True,
            "data": serializer.data
        })

    @action(detail=False, methods=['post'], permission_classes=[permissions.IsAdminUser])
    def valider_paiement_manuel(self, request):
        """
        Valide yon peman manyèl (pa admin), aktive kont PRO_20 a epi voye notifikasyon.
        """
        payment_id = request.data.get('payment_id')
        if not payment_id:
            return Response({"success": False, "error": "payment_id obligatwa."}, status=status.HTTP_400_BAD_REQUEST)

        paiement = PaiementManuel.objects.filter(pk=payment_id).first()
        if not paiement:
            return Response({"success": False, "error": "Peman sa pa egziste."}, status=status.HTTP_404_NOT_FOUND)

        if paiement.status == 'approved':
            return Response({"success": False, "error": "Peman sa te apwouve deja."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            paiement.status = 'approved'
            paiement.validated_at = timezone.now()
            paiement.validated_by = request.user
            paiement.save(update_fields=['status', 'validated_at', 'validated_by'])

            # Aktive pwofil itilizatè a
            target_user = paiement.user
            profil = getattr(target_user, 'profil', None)
            if profil:
                profil.is_pro = True
                profil.plan = "PRO_20"
                profil.save(update_fields=['is_pro', 'plan'])

            # Notifikasyon felisitasyon
            try:
                from API.models import ExileNotification
                import uuid
                ExileNotification.objects.create(
                    notif_id=f"notif_approved_{target_user.id}_{uuid.uuid4().hex[:6]}",
                    user_uuid=str(target_user.id),
                    type="premium_activated",
                    title="⭐ Felisitasyon ! Kont Premium ou aktive",
                    message=f"Peman Natcash (ID: {paiement.transaction_id}) ou a valide avèk siksè pa EXILE PLATEFORME. Ou gen aksè PRO kounye a !",
                    action_button=json.dumps({"label": "Wè paramèt yo", "actionUrl": "/pro/settings"})
                )
            except Exception as e:
                print(f"[Natcash Approved Notif Warning] {e}")

        serializer = PaiementManuelSerializer(paiement, context={'request': request})
        return Response({
            "success": True,
            "message": f"Peman {paiement.transaction_id} valide avèk siksè pou {target_user.username}.",
            "data": serializer.data
        })

    @action(detail=False, methods=['post'], permission_classes=[permissions.IsAdminUser])
    def rejeter_paiement_manuel(self, request):
        """
        Rejte yon peman manyèl ak yon ti nòt esplikasyon.
        """
        payment_id = request.data.get('payment_id')
        reason = (request.data.get('reason') or 'Enfòmasyon tranzaksyon an pa koresponn ak resi Natcash nou an.').strip()
        if not payment_id:
            return Response({"success": False, "error": "payment_id obligatwa."}, status=status.HTTP_400_BAD_REQUEST)

        paiement = PaiementManuel.objects.filter(pk=payment_id).first()
        if not paiement:
            return Response({"success": False, "error": "Peman sa pa egziste."}, status=status.HTTP_404_NOT_FOUND)

        paiement.status = 'rejected'
        paiement.admin_notes = reason
        paiement.validated_at = timezone.now()
        paiement.validated_by = request.user
        paiement.save(update_fields=['status', 'admin_notes', 'validated_at', 'validated_by'])

        try:
            from API.models import ExileNotification
            import uuid
            ExileNotification.objects.create(
                notif_id=f"notif_rejected_{paiement.user.id}_{uuid.uuid4().hex[:6]}",
                user_uuid=str(paiement.user.id),
                type="payment_rejected",
                title="⚠️ Peman Natcash rejte",
                message=f"Tranzaksyon Natcash (ID: {paiement.transaction_id}) ou a pa t ka valide. Rezon: {reason}",
                action_button=json.dumps({"label": "Kontakte Sipò", "actionUrl": "/pro/settings"})
            )
        except Exception as e:
            print(f"[Natcash Reject Notif Warning] {e}")

        serializer = PaiementManuelSerializer(paiement, context={'request': request})
        return Response({
            "success": True,
            "message": f"Peman {paiement.transaction_id} rejte.",
            "data": serializer.data
        })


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
        Retourne le fil réel complet des vidéos :
        1. Publiées directement par les professionnels abonnés
        2. Partagées par les professionnels abonnés (vidéos d'autres créateurs)
        Prend en charge le filtrage par profession / catégorie / créateur.
        """
        from django.db.models import Q, Value, CharField
        from django.db.models.functions import Coalesce

        user = request.user
        professionnel_ids = list(
            Abonnement.objects.filter(user=user).values_list('professionnel_id', flat=True)
        )

        category = request.query_params.get('category', '').strip()
        profession = request.query_params.get('profession', '').strip()
        creator_id = request.query_params.get('creator_id', '').strip()

        # ── 1. Vidéos publiées directement par les créateurs suivis ──
        direct_qs = Video.objects.filter(
            owner_id__in=professionnel_ids,
            is_public=True
        ).select_related('owner', 'owner__profil')

        if creator_id and creator_id != 'all':
            direct_qs = direct_qs.filter(owner_id=creator_id)

        if category and category != 'all':
            direct_qs = direct_qs.filter(category__iexact=category)

        if profession and profession != 'all':
            direct_qs = direct_qs.filter(owner__profil__profession__icontains=profession)

        # ── 2. Vidéos partagées par les créateurs suivis ──
        shared_video_ids = list(
            VideoShare.objects.filter(
                shared_by_id__in=professionnel_ids
            ).values_list('video_id', flat=True)
        )

        shared_qs = Video.objects.filter(
            pk__in=shared_video_ids,
            is_public=True
        ).select_related('owner', 'owner__profil')

        if creator_id and creator_id != 'all':
            # Si filtre par créateur: montrer aussi les vidéos qu'il a partagées
            shared_qs = Video.objects.filter(
                pk__in=VideoShare.objects.filter(
                    shared_by_id=creator_id
                ).values_list('video_id', flat=True),
                is_public=True
            ).select_related('owner', 'owner__profil')

        if category and category != 'all':
            shared_qs = shared_qs.filter(category__iexact=category)

        if profession and profession != 'all':
            shared_qs = shared_qs.filter(owner__profil__profession__icontains=profession)

        # ── 3. Fusionner et dédupliquer par ID, trier par date ──
        direct_ids = set(direct_qs.values_list('id', flat=True))
        shared_ids = set(shared_qs.values_list('id', flat=True))
        all_video_ids = direct_ids | shared_ids

        # Queryset final unifié avec tri chronologique
        final_qs = Video.objects.filter(
            pk__in=all_video_ids,
            is_public=True
        ).select_related('owner', 'owner__profil').order_by('-created_at')

        serializer = VideoSerializer(final_qs, many=True, context={'request': request})
        return Response({
            "count": final_qs.count(),
            "results": serializer.data
        })

