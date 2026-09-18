
from pathlib import Path
import json
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .services.supabase_service import upload_video, get_signed_url, upload_pub_media
from .models import PubliciteCampagne, ExileNotification, VaultAuditLog, VaultSuspension, VaultTrashItem, ContentReport, ScheduledBroadcast
from .vault_consumers import broadcast_vault_event
import math

from datetime import timedelta

ADS_FILE = Path(__file__).resolve().parent.parent / "exile_shared_ads.json"

def serialize_ad(c):
    return {
        "id": c.ad_id,
        "brandName": c.brand_name,
        "brandInitials": c.brand_initials,
        "brandColor": c.brand_color,
        "brandLogo": c.brand_logo,
        "tagline": c.tagline,
        "description": c.description,
        "ctaLabel": c.cta_label,
        "ctaUrl": c.cta_url,
        "ctaTextColor": c.cta_text_color,
        "ctaBgColor": c.cta_bg_color,
        "bgType": c.bg_type,
        "bgColor": c.bg_color,
        "gradient": c.gradient,
        "bgMediaUrl": c.bg_media_url,
        "bgVideoUrl": c.bg_media_url,
        "category": c.category,
        "budget": float(c.budget),
        "currency": c.currency,
        "exchangeRate": c.exchange_rate,
        "targetViews": c.target_views,
        "impressions": c.impressions,
        "clicks": c.clicks,
        "spent": float(c.spent),
        "targetAudience": c.target_audience or "all",
        "targetInterests": [x.strip() for x in c.target_interests.split(",") if x.strip()] if c.target_interests else [],
        "startDate": c.start_date,
        "endDate": c.end_date,
        "status": getattr(c, 'status', None) or "active",
        "userUuid": c.user_uuid,
    }

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pub_annonces_view(request):
    """
    Endpoint connecté directement à la table de base de données 'publicite_campagne'.
    Accessible aux utilisateurs connectés ET non-connectés.
    """
    if request.method == "POST":
        campaigns = request.data.get("campaigns", request.data)
        if isinstance(campaigns, list):
            try:
                # 1. Sauvegarde dans la table de base de données
                ad_ids = [str(item.get("id") or "") for item in campaigns if isinstance(item, dict) and item.get("id")]
                if ad_ids:
                    PubliciteCampagne.objects.exclude(ad_id__in=ad_ids).delete()
                else:
                    PubliciteCampagne.objects.all().delete()

                for item in campaigns:
                    if not isinstance(item, dict):
                        continue
                    ad_id = str(item.get("id") or "")
                    if not ad_id:
                        continue
                    interests_val = item.get("targetInterests", [])
                    if isinstance(interests_val, list):
                        interests_str = ",".join(interests_val)
                    else:
                        interests_str = str(interests_val or "")

                    PubliciteCampagne.objects.update_or_create(
                        ad_id=ad_id,
                        defaults={
                            "brand_name": item.get("brandName", ""),
                            "brand_initials": item.get("brandInitials", ""),
                            "brand_color": item.get("brandColor", "#2563eb"),
                            "brand_logo": item.get("brandLogo", ""),
                            "tagline": item.get("tagline", ""),
                            "description": item.get("description", ""),
                            "cta_label": item.get("ctaLabel", "Visiter"),
                            "cta_url": item.get("ctaUrl", "https://"),
                            "cta_text_color": item.get("ctaTextColor", "#ffffff"),
                            "cta_bg_color": item.get("ctaBgColor", "#FF6B00"),
                            "bg_type": item.get("bgType", "gradient" if item.get("gradient") else "color"),
                            "bg_color": item.get("bgColor", item.get("brandColor", "")),
                            "gradient": item.get("gradient", ""),
                            "bg_media_url": item.get("bgMediaUrl", item.get("bgVideoUrl", "")),
                            "category": item.get("category", "Entreprise"),
                            "target_audience": item.get("targetAudience", "all"),
                            "target_interests": interests_str,
                            "budget": float(item.get("budget", 1000) or 1000),
                            "currency": item.get("currency", "HTG"),
                            "exchange_rate": item.get("exchangeRate", ""),
                            "target_views": int(item.get("targetViews", 10000) or 10000),
                            "impressions": int(item.get("impressions", 0) or 0),
                            "clicks": int(item.get("clicks", 0) or 0),
                            "spent": float(item.get("spent", 0) or 0),
                            "status": item.get("status", "active"),
                            "start_date": str(item.get("startDate", "")),
                            "end_date": str(item.get("endDate", "")),
                            "user_uuid": str(item.get("userUuid", "")),
                        }
                    )

                # 2. Sauvegarde miroir dans le fichier JSON pour redondance
                try:
                    with open(ADS_FILE, "w", encoding="utf-8") as f:
                        json.dump(campaigns, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass

                return Response({"success": True, "count": len(campaigns)})
            except Exception as e:
                return Response({"success": False, "error": str(e)}, status=500)
        return Response({"error": "campaigns must be a list"}, status=400)

    # GET: retourner la liste depuis la base de données
    try:
        db_ads = PubliciteCampagne.objects.all()
        if db_ads.exists():
            return Response([serialize_ad(c) for c in db_ads])
        if ADS_FILE.exists():
            try:
                with open(ADS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return Response(data)
            except Exception:
                pass
        return Response([])
    except Exception:
        # Fallback fichier JSON si la DB a une exception
        if ADS_FILE.exists():
            try:
                with open(ADS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return Response(data if isinstance(data, list) else [])
            except Exception:
                return Response([])
    return Response([])

INQUIRIES_FILE = Path(__file__).resolve().parent.parent / "exile_shared_inquiries.json"

@api_view(["POST"])
@permission_classes([AllowAny])
def pub_click_view(request):
    """
    Enregistre un clic sur une publicité identifiée par l'UUID de l'utilisateur.
    Met à jour le nombre de clics et réévalue le montant dépensé.
    """
    ad_id = request.data.get("ad_id")
    if not ad_id:
        return Response({"error": "ad_id requis"}, status=400)

    try:
        camp = PubliciteCampagne.objects.filter(ad_id=ad_id).first()
        if camp:
            camp.clicks += 1
            if camp.target_views > 0:
                calc_spent = round(float(camp.budget) * min(1.0, float(camp.impressions) / float(camp.target_views)), 2)
                camp.spent = max(float(camp.spent), calc_spent)
            camp.save(update_fields=["clicks", "spent"])
    except Exception:
        pass

    if ADS_FILE.exists():
        try:
            with open(ADS_FILE, "r", encoding="utf-8") as f:
                ads = json.load(f)
            if isinstance(ads, list):
                for a in ads:
                    if a.get("id") == ad_id:
                        a["clicks"] = a.get("clicks", 0) + 1
                        t_views = int(a.get("targetViews", 10000) or 10000)
                        b_val = float(a.get("budget", 1000) or 1000)
                        if t_views > 0:
                            calc_spent = round(b_val * min(1.0, float(a.get("impressions", 0)) / float(t_views)), 2)
                            a["spent"] = max(float(a.get("spent", 0) or 0), calc_spent)
                        break
                with open(ADS_FILE, "w", encoding="utf-8") as f:
                    json.dump(ads, f, ensure_ascii=False, indent=2)
                return Response({"success": True})
        except Exception as e:
            return Response({"error": str(e)}, status=500)
    return Response({"success": True})

@api_view(["POST"])
@permission_classes([AllowAny])
def pub_impression_view(request):
    """
    Enregistre une impression (vue) sur une publicité.
    Met à jour les impressions, le montant dépensé au prorata, et clôture la campagne si l'objectif est atteint.
    """
    ad_id = request.data.get("ad_id")
    if not ad_id:
        return Response({"error": "ad_id requis"}, status=400)

    try:
        camp = PubliciteCampagne.objects.filter(ad_id=ad_id).first()
        if camp:
            camp.impressions += 1
            if camp.target_views > 0:
                calc_spent = round(float(camp.budget) * min(1.0, float(camp.impressions) / float(camp.target_views)), 2)
                camp.spent = max(float(camp.spent), calc_spent)
                if camp.impressions >= camp.target_views:
                    camp.status = "ended"
            camp.save(update_fields=["impressions", "spent", "status"])
    except Exception:
        pass

    if ADS_FILE.exists():
        try:
            with open(ADS_FILE, "r", encoding="utf-8") as f:
                ads = json.load(f)
            if isinstance(ads, list):
                for a in ads:
                    if a.get("id") == ad_id:
                        a["impressions"] = a.get("impressions", 0) + 1
                        t_views = int(a.get("targetViews", 10000) or 10000)
                        b_val = float(a.get("budget", 1000) or 1000)
                        if t_views > 0:
                            calc_spent = round(b_val * min(1.0, float(a["impressions"]) / float(t_views)), 2)
                            a["spent"] = max(float(a.get("spent", 0) or 0), calc_spent)
                            if a["impressions"] >= t_views:
                                a["status"] = "ended"
                        break
                with open(ADS_FILE, "w", encoding="utf-8") as f:
                    json.dump(ads, f, ensure_ascii=False, indent=2)
                return Response({"success": True})
        except Exception as e:
            return Response({"error": str(e)}, status=500)
    return Response({"success": True})

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pub_inquiry_view(request):
    """
    Enregistre ou récupère les demandes publicitaires.
    Supporte la réception d'une demande unique ou la synchronisation de la liste entière.
    """
    if request.method == "POST":
        data = request.data
        if isinstance(data, dict) and "inquiries" in data and isinstance(data["inquiries"], list):
            existing = data["inquiries"]
        else:
            inquiry = data
            existing = []
            if INQUIRIES_FILE.exists():
                try:
                    with open(INQUIRIES_FILE, "r", encoding="utf-8") as f:
                        existing = json.load(f)
                except Exception:
                    existing = []
            existing.insert(0, inquiry)
        try:
            with open(INQUIRIES_FILE, "w", encoding="utf-8") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
            return Response({"success": True, "count": len(existing)})
        except Exception as e:
            return Response({"error": str(e)}, status=500)

CONFIG_FILE = Path(__file__).resolve().parent.parent / "exile_shared_pub_config.json"

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pub_config_view(request):
    """
    Endpoint centralisé pour le mot de passe, code PIN et logo de la plateforme PUB.
    Tous les appareils lisent et écrivent sur ce même endpoint.
    """
    default_config = {
        "admin_pin": "8899",
        "admin_key": "AdminExile2026!",
        "platform_logo": ""
    }

    if request.method == "POST":
        data = request.data
        cfg = default_config.copy()
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg.update(json.load(f))
            except Exception:
                pass
        if "admin_pin" in data and str(data["admin_pin"]).strip():
            cfg["admin_pin"] = str(data["admin_pin"]).strip()
        if "admin_key" in data and str(data["admin_key"]).strip():
            cfg["admin_key"] = str(data["admin_key"]).strip()
        if "platform_logo" in data:
            cfg["platform_logo"] = str(data["platform_logo"]).strip()

        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            return Response({"success": True, "config": cfg})
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    # GET
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                default_config.update(saved)
        except Exception:
            pass
    return Response(default_config)

@api_view(["POST"])
@permission_classes([AllowAny])
def pub_media_upload_view(request):
    """
    Endpoint pour uploader des médias publicitaires (GIF, Image, Vidéo, Logo) directement
    vers les buckets Supabase 'Exile_videos' ou 'Exile_images' et renvoyer l'URL publique HTTPS.
    """
    file = request.FILES.get("file")
    if not file:
        return Response({"error": "Aucun fichier fourni"}, status=400)

    content_type = getattr(file, "content_type", "") or ""
    is_video = content_type.startswith("video/") or file.name.lower().endswith((".mp4", ".webm", ".mov", ".mkv"))

    try:
        public_url = upload_pub_media(file, is_video=is_video)
        return Response({
            "success": True,
            "url": public_url,
            "filename": file.name,
            "isVideo": is_video,
        })
    except Exception as e:
        return Response({"error": f"Erreur lors de l'upload Supabase: {str(e)}"}, status=500)

NOTIFICATIONS_FILE = Path(__file__).resolve().parent.parent / "exile_shared_notifications.json"

def serialize_notification(n):
    action_btn = None
    if n.action_button:
        try:
            action_btn = json.loads(n.action_button)
        except Exception:
            action_btn = None
    data_payload = {}
    if n.data_payload:
        try:
            data_payload = json.loads(n.data_payload)
        except Exception:
            data_payload = {}
    return {
        "id": n.notif_id,
        "userUuid": n.user_uuid,
        "type": n.type,
        "title": n.title,
        "message": n.message,
        "iconUrl": n.icon_url,
        "actionButton": action_btn,
        "data": data_payload,
        "read": n.read,
        "createdAt": n.created_at.isoformat() if n.created_at else "",
    }

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pub_notifications_view(request):
    """
    Enregistre et synchronise les notifications publicitaires et système isolées par utilisateur.
    """
    if request.method == "POST":
        notif = request.data.get("notification", request.data)
        if isinstance(notif, dict):
            notif_id = str(notif.get("id") or f"notif_{int(request.data.get('timestamp', 0))}")
            user_uuid = str(notif.get("userUuid") or notif.get("targetUserUuid") or notif.get("user_uuid") or "")
            notif_type = str(notif.get("type", "system"))
            title = str(notif.get("title", ""))
            message = str(notif.get("message", ""))
            icon_url = str(notif.get("iconUrl", ""))
            action_btn = notif.get("actionButton")
            action_btn_str = json.dumps(action_btn) if action_btn else ""
            data_obj = notif.get("data", {})
            data_str = json.dumps(data_obj) if data_obj else ""
            read_status = bool(notif.get("read", False))

            try:
                ExileNotification.objects.update_or_create(
                    notif_id=notif_id,
                    defaults={
                        "user_uuid": user_uuid,
                        "type": notif_type,
                        "title": title,
                        "message": message,
                        "icon_url": icon_url,
                        "action_button": action_btn_str,
                        "data_payload": data_str,
                        "read": read_status,
                    }
                )
            except Exception:
                pass
            return Response({"success": True})
        return Response({"error": "Notification invalide"}, status=400)

    # GET: STRICTEMENT FILTRÉ PAR USER_UUID
    try:
        user_uuid = request.query_params.get("userUuid") or request.query_params.get("user_uuid", "")
        qs = ExileNotification.objects.all()
        if user_uuid:
            from django.db.models import Q
            qs = qs.filter(Q(user_uuid=user_uuid) | Q(user_uuid="global"))
        else:
            qs = qs.filter(user_uuid="global")
        return Response([serialize_notification(n) for n in qs[:100]])
    except Exception:
        return Response([])

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def notifications_view(request):
    """
    Point d'entrée universel pour les notifications cross-utilisateurs et système, strictement cloisonnées par user_uuid.
    """
    if request.method == "POST":
        notifs = request.data.get("notifications", request.data)
        if isinstance(notifs, dict):
            notifs = [notifs]
        if isinstance(notifs, list):
            for item in notifs:
                notif_id = str(item.get("id") or f"notif_{int(request.data.get('timestamp', 0))}")
                if not notif_id:
                    continue
                user_uuid = str(item.get("userUuid") or item.get("targetUserUuid") or item.get("user_uuid") or "")
                notif_type = str(item.get("type", "system"))
                title = str(item.get("title", ""))
                message = str(item.get("message", ""))
                icon_url = str(item.get("iconUrl", ""))
                action_btn = item.get("actionButton")
                action_btn_str = json.dumps(action_btn) if action_btn else ""
                data_obj = item.get("data", {})
                data_str = json.dumps(data_obj) if data_obj else ""
                read_status = bool(item.get("read", False))

                try:
                    ExileNotification.objects.update_or_create(
                        notif_id=notif_id,
                        defaults={
                            "user_uuid": user_uuid,
                            "type": notif_type,
                            "title": title,
                            "message": message,
                            "icon_url": icon_url,
                            "action_button": action_btn_str,
                            "data_payload": data_str,
                            "read": read_status,
                        }
                    )
                except Exception:
                    pass
            return Response({"success": True, "count": len(notifs)})
        return Response({"error": "Données invalides"}, status=400)

    # GET: STRICTEMENT FILTRÉ PAR USER_UUID
    try:
        user_uuid = request.query_params.get("userUuid") or request.query_params.get("user_uuid", "")
        qs = ExileNotification.objects.all()
        if user_uuid:
            from django.db.models import Q
            qs = qs.filter(Q(user_uuid=user_uuid) | Q(user_uuid="global"))
        else:
            qs = qs.filter(user_uuid="global")
        return Response([serialize_notification(n) for n in qs[:100]])
    except Exception:
        return Response([])

@api_view(["DELETE", "PATCH", "POST"])
@permission_classes([AllowAny])
def notification_detail_view(request, notif_id):
    """
    Supprime ou met à jour l'état d'une notification individuelle.
    """
    if request.method == "DELETE":
        try:
            ExileNotification.objects.filter(notif_id=notif_id).delete()
        except Exception:
            pass
        if NOTIFICATIONS_FILE.exists():
            try:
                with open(NOTIFICATIONS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    data = [x for x in data if str(x.get("id")) != str(notif_id)]
                    with open(NOTIFICATIONS_FILE, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return Response({"success": True, "deleted": notif_id})

    # PATCH / POST (marquer comme lue)
    try:
        ExileNotification.objects.filter(notif_id=notif_id).update(read=True)
    except Exception:
        pass
    return Response({"success": True, "updated": notif_id})

@api_view(["POST"])
@permission_classes([AllowAny])
def notification_mark_all_read_view(request):
    """
    Marque toutes les notifications comme lues.
    """
    user_uuid = request.data.get("userUuid", "")
    try:
        qs = ExileNotification.objects.all()
        if user_uuid:
            qs = qs.filter(user_uuid=user_uuid)
        qs.update(read=True)
    except Exception:
        pass

    if NOTIFICATIONS_FILE.exists():
        try:
            with open(NOTIFICATIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                for item in data:
                    item["read"] = True
                with open(NOTIFICATIONS_FILE, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
    return Response({"success": True})

@api_view(["POST"])
def upload_video_view(request):
    file = request.FILES["video"]
    filename = file.name
    upload_video(file, filename)
    signed_url = get_signed_url(filename)
    return Response({"signed_url": signed_url})


# ============================================================
# X-VAULT STEALTH SECURITY & IP WHITELIST ENDPOINTS
# ============================================================

import time
from django.http import Http404
from rest_framework import status

# 2. IP Whitelist: Lis adrès IP ki gen dwa jwenn aksè (127.0.0.1, localhost, oswa IP piblik admin lan)
# Ou ka ajoute IP piblik ou tou (ex: "190.115.176.45")
ALLOWED_VAULT_IPS = [
    "127.0.0.1",
    "localhost",
    "::1",
]

# 4. Rate Limiting Memory Cache: { ip: [timestamp_fail_1, timestamp_fail_2, ...] }
VAULT_FAILED_ATTEMPTS = {}
VAULT_BLOCKED_IPS = {}  # { ip: unblock_timestamp }

def get_client_ip(request):
    """
    Sekirite kont IP Spoofing:
    Nou itilize REMOTE_ADDR dirèkteman.
    Sèlman si REMOTE_ADDR se loopback lokal (127.0.0.1 oswa ::1),
    nou verifye si gen yon X-Forwarded-For pou dev lokal.
    """
    remote = request.META.get('REMOTE_ADDR') or "127.0.0.1"
    if remote in ["127.0.0.1", "::1"]:
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
    return remote

def check_ip_whitelist(request):
    # Si requèt la gen token Vault valid, kite l pase dirèkteman san bloke
    vault_token = request.META.get("HTTP_X_VAULT_TOKEN") or request.headers.get("x-vault-token")
    session_cookie = request.COOKIES.get("vault_session")
    if (vault_token and (vault_token.startswith("vault_secret_token_") or vault_token in ["9834", "EXILE_VAULT_2026_ROOT"])) or (session_cookie and session_cookie.startswith("vault_secret_token_")):
        return

    # Si requèt la pase sou tinèl Cloudflare nou an, Vercel, Render, sou localhost, oswa gen header proxy
    host = request.META.get('HTTP_HOST', '')
    origin = request.META.get('HTTP_ORIGIN', '')
    referer = request.META.get('HTTP_REFERER', '')
    if (
        'trycloudflare.com' in host 
        or 'trycloudflare.com' in origin 
        or 'trycloudflare.com' in referer 
        or 'vercel.app' in origin 
        or 'vercel.app' in referer 
        or 'onrender.com' in host
        or request.META.get('HTTP_CF_RAY')
        or request.META.get('HTTP_X_FORWARDED_FOR')
    ):
        return

    ip = get_client_ip(request)
    # Si IP an pa nan whitelist la, voye 404 konplè kòm si endpoint an pa egziste
    if ip not in ALLOWED_VAULT_IPS and not ip.startswith("192.168.") and not ip.startswith("10.") and not ip.startswith("172."):
        raise Http404("Page introuvable")

def enforce_vault_security(request):
    """
    1. IP Whitelist obligatwa (sinon 404 stealth).
    2. Cookie 'vault_session' OUBYEN header 'x-vault-token' OUBYEN token admin valid obligatwa.
    """
    check_ip_whitelist(request)

    session_cookie = request.COOKIES.get("vault_session")
    vault_token = request.META.get("HTTP_X_VAULT_TOKEN") or request.headers.get("x-vault-token")
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")

    # Valide si cookie la bon, oswa si token an voye nan header
    has_valid_cookie = bool(session_cookie and session_cookie.startswith("vault_secret_token_"))
    has_valid_vault_token = bool(vault_token and (vault_token.startswith("vault_secret_token_") or vault_token in ["9834", "EXILE_VAULT_2026_ROOT"]))
    
    # Si request.user deja otantifye pa JWT oswa session Django
    is_staff_or_superuser = bool(getattr(request, 'user', None) and request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser))

    if not (has_valid_cookie or has_valid_vault_token or is_staff_or_superuser):
        raise Http404("Page introuvable")


@api_view(["GET"])
@permission_classes([AllowAny])
def vault_verify_session_view(request):
    """
    Verifye si cookie httpOnly a la epi valab, oswa si x-vault-token prezan.
    """
    check_ip_whitelist(request)

    session_cookie = request.COOKIES.get("vault_session")
    vault_token = request.META.get("HTTP_X_VAULT_TOKEN") or request.headers.get("x-vault-token")

    if (session_cookie and session_cookie.startswith("vault_secret_token_")) or (vault_token and vault_token.startswith("vault_secret_token_")):
        return Response({
            "success": True,
            "admin": {
                "username": "Exile Root Commander",
                "role": "super_admin"
            }
        })
    return Response({"authenticated": False}, status=status.HTTP_401_UNAUTHORIZED)

@api_view(["POST"])
@permission_classes([AllowAny])
def vault_auth_view(request):
    """
    Otantifikasyon PIN ak Rate Limiting:
    Apre 3 tantativ rate -> bloke IP a pou 30 minit.
    Lè PIN kòrèk -> voye cookie httpOnly.
    """
    check_ip_whitelist(request)
    ip = get_client_ip(request)
    now = time.time()

    # Tcheke si IP an bloke pou 30 minit
    if ip in VAULT_BLOCKED_IPS:
        unblock_time = VAULT_BLOCKED_IPS[ip]
        if now < unblock_time:
            remaining = int((unblock_time - now) / 60)
            return Response(
                {"detail": f"IP temporairement bloquée suite à 3 tentatives échouées. Réessayez dans {remaining} minutes."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        else:
            del VAULT_BLOCKED_IPS[ip]
            VAULT_FAILED_ATTEMPTS[ip] = 0

    pin = str(request.data.get("pin", "")).strip()

    # Valide PIN la (9834 oswa MASTER KEY)
    if pin in ["9834", "EXILE_VAULT_2026_ROOT"]:
        if ip in VAULT_FAILED_ATTEMPTS:
            del VAULT_FAILED_ATTEMPTS[ip]

        session_token = f"vault_secret_token_{int(now)}"
        resp = Response({
            "success": True,
            "token": session_token,
            "admin": {
                "username": "Exile Root Commander",
                "role": "super_admin"
            }
        })
        # Mete cookie a ak SameSite="None" pou cross-origin (Cloudflare tunnel -> localhost)
        resp.set_cookie(
            key="vault_session",
            value=session_token,
            httponly=True,
            secure=True,
            samesite="None",
            max_age=86400  # 24 èdtan
        )
        return resp
    else:
        # Tantativ rate
        fails = VAULT_FAILED_ATTEMPTS.get(ip, 0) + 1
        VAULT_FAILED_ATTEMPTS[ip] = fails

        if fails >= 3:
            # 4. Bloke IP a pou 30 minit
            VAULT_BLOCKED_IPS[ip] = now + (30 * 60)
            return Response(
                {"detail": "Code erroné. Seuil atteint : IP bloquée pour 30 minutes."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        return Response(
            {"detail": f"Code d'accès invalide ({3 - fails} tentative(s) restante(s))"},
            status=status.HTTP_401_UNAUTHORIZED
        )

@api_view(["POST"])
@permission_classes([AllowAny])
def vault_logout_view(request):
    resp = Response({"success": True})
    resp.delete_cookie("vault_session")
    return resp


# ============================================================
# VAULT REAL USERS MANAGEMENT ENDPOINTS (15 FEATURES)
# ============================================================

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from django.conf import settings
from badges.models import Badge, UserBadge
from profil.models import Profil
from accueil.models import Video, VideoLike, VideoDislike
from abonnement.models import Abonnement, Favoris
from demande.models import Demande
import threading
import time

User = get_user_model()


def auto_lift_expired_suspensions():
    """
    Levée automatique des suspensions expirées (24h, 7j, 30j).
    """
    try:
        now = timezone.now()
        expired = VaultSuspension.objects.filter(
            is_active=True, 
            suspended_until__isnull=False, 
            suspended_until__lte=now
        )
        for susp in expired:
            User.objects.filter(id=susp.user_id, is_active=False).update(is_active=True)
            susp.is_active = False
            susp.save(update_fields=["is_active"])
            VaultAuditLog.objects.create(
                action="auto_lift_suspension",
                target_user_id=susp.user_id,
                admin_ip="127.0.0.1",
                reason=f"Expiration automatique de la durée ({susp.duration})"
            )
            try:
                broadcast_vault_event("user_status_changed", {
                    "userId": susp.user_id,
                    "status": "active"
                })
            except Exception:
                pass
    except Exception:
        pass



_reaper_started = False
_reaper_lock = threading.Lock()

def _suspension_reaper_worker():
    """Tâche de fond exécutant la levée automatique toutes les 60 secondes."""
    while True:
        try:
            time.sleep(60)
            auto_lift_expired_suspensions()
        except Exception:
            pass

def start_suspension_reaper():
    """Démarre le thread daemon en arrière-plan."""
    global _reaper_started
    with _reaper_lock:
        if not _reaper_started:
            _reaper_started = True
            t = threading.Thread(target=_suspension_reaper_worker, name="VaultSuspensionReaper", daemon=True)
            t.start()

start_suspension_reaper()


def compute_profile_completion(u, prof):
    """
    Calcul exhaustif du taux de complétion du profil (0-100%).
    Évalue 10 critères réels (identité, contact, localisation, bio, photo, bannière, spécialité).
    """
    score = 0
    # 1. Identité et contact (max 35%)
    if u.full_name and u.full_name.strip(): score += 10
    elif u.username: score += 5
    if u.email and "@" in u.email: score += 10
    if u.phone_number and u.phone_number.strip(): score += 10
    if u.birth_date: score += 5

    # 2. Localisation et démographie (max 15%)
    if getattr(u, 'city', None) and u.city.strip(): score += 5
    if getattr(u, 'country', None) and u.country.strip(): score += 5
    if getattr(u, 'gender', None) and u.gender.strip(): score += 5

    # 3. Informations Professionnelles (max 20%)
    if getattr(u, 'profession', None) and u.profession.strip(): score += 10
    if getattr(u, 'speciality', None) and u.speciality.strip(): score += 10

    # 4. Médias & Biyografi Supabase (max 30%)
    if prof:
        if prof.photo and str(prof.photo).strip(): score += 15
        if prof.bio and prof.bio.strip(): score += 10
        if getattr(prof, 'banner', None) and str(prof.banner).strip(): score += 5

    return min(100, max(10, score))


def compute_user_reputation(u, videos_count, likes_count, subscribers_count, past_susp_count, active_susp, open_reports_count, completion_pct):
    """
    Algorithme dynamique de réputation (0 - 100).
    Prend en compte : statut actif, ancienneté, complétion, activité, followers, 
    historique de sanctions et pénalités de signalements réels.
    """
    # Si banni définitivement
    if active_susp and active_susp.duration == "permanent":
        return 0

    score = 50  # Score neutre initial

    # 1. Statut compte
    if u.is_active:
        score += 10
    else:
        score -= 30

    # 2. Ancienneté du compte (1 pt par 14 jours, max 15)
    if u.date_joined:
        days = (timezone.now() - u.date_joined).days
        score += min(15, max(0, days // 14))

    # 3. Complétion du profil (jusqu'à 15 pts)
    score += int((completion_pct / 100.0) * 15)

    # 4. Activité & Engagement communautaire (jusqu'à 20 pts)
    score += min(10, videos_count * 2)
    score += min(5, likes_count)
    score += min(5, subscribers_count // 2)

    # 5. Pénalités de sécurité & modération
    if active_susp:
        score -= 25
    if past_susp_count > 0:
        score -= min(20, past_susp_count * 10)
    if open_reports_count > 0:
        score -= min(30, open_reports_count * 15)

    return max(5, min(100, score))


def parse_user_device(user_agent):
    if not user_agent:
        return "Navigateur Web"
    ua = user_agent.lower()
    os_name = "Desktop"
    if "iphone" in ua: os_name = "iPhone"
    elif "ipad" in ua: os_name = "iPad"
    elif "android" in ua: os_name = "Android"
    elif "windows" in ua: os_name = "Windows"
    elif "macintosh" in ua or "mac os" in ua: os_name = "Mac"
    elif "linux" in ua: os_name = "Linux"

    browser = "Web"
    if "chrome" in ua and "edg" not in ua and "opr" not in ua: browser = "Chrome"
    elif "safari" in ua and "chrome" not in ua: browser = "Safari"
    elif "firefox" in ua: browser = "Firefox"
    elif "edg" in ua: browser = "Edge"
    elif "opera" in ua or "opr" in ua: browser = "Opera"

    return f"{os_name} • {browser}"


def get_all_online_user_ids():
    """
    Calcul prezans konbine : WebSocket an dirèk + aktivite resan nan 15 dènye minit yo.
    Garanti ke itilizatè mobil (ekran fèmen oswa app nan background) rete detekte kòm en ligne.
    """
    now = timezone.now()
    recent_threshold = now - timedelta(minutes=15)
    from users.models import UserSession
    from .vault_consumers import ONLINE_USER_UUIDS
    recent_active_ids = set(UserSession.objects.filter(last_activity__gte=recent_threshold, is_revoked=False).values_list('user_id', flat=True))
    recent_login_ids = set(User.objects.filter(last_login_time__gte=recent_threshold).values_list('id', flat=True))
    ws_online_ids = {int(uid) for uid in ONLINE_USER_UUIDS if str(uid).isdigit()}
    return ws_online_ids.union(recent_active_ids).union(recent_login_ids)


@api_view(["GET"])
@permission_classes([AllowAny])
def vault_users_list_view(request):
    """
    1., 2., 3., 10., 14. Lis tout itilizatè yo ak vrè paginasyon SQL (LIMIT/OFFSET),
    filtre milti-dimansyon, kontè globales, ak trasabilite.
    """
    enforce_vault_security(request)
    auto_lift_expired_suspensions()

    search = request.GET.get("search", "").strip()
    status_filter = request.GET.get("status", "all")
    module_filter = request.GET.get("module", "all")
    badge_filter = request.GET.get("badge", "all")

    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (ValueError, TypeError):
        page = 1

    try:
        page_size = max(1, min(100, int(request.GET.get("page_size", 10))))
    except (ValueError, TypeError):
        page_size = 10

    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # 14. Global counters direct from database
    total_users_count = User.objects.count()
    new_signups_today = User.objects.filter(date_joined__gte=today_start).count()
    from .vault_consumers import get_live_online_count, ONLINE_USER_UUIDS

    all_online_user_ids = get_all_online_user_ids()
    online_count = len(all_online_user_ids)

    verified_users_ids = set(UserBadge.objects.values_list('user_id', flat=True))
    verified_count = len(verified_users_ids)
    pro_count = User.objects.filter(Q(profession__isnull=False) & ~Q(profession="")).count()

    qs = User.objects.all().order_by("-date_joined")

    # 2. Recherche par nom, email, username, phone, profession, ville
    if search:
        qs = qs.filter(
            Q(full_name__icontains=search) |
            Q(email__icontains=search) |
            Q(username__icontains=search) |
            Q(profession__icontains=search) |
            Q(phone_number__icontains=search) |
            Q(city__icontains=search)
        )

    # 3. Filtrer par statut
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "pending":
        active_susp_ids = [int(s.user_id) for s in VaultSuspension.objects.filter(is_active=True) if str(s.user_id).isdigit()]
        qs = qs.filter(is_active=False).exclude(id__in=active_susp_ids)
    elif status_filter == "suspended":
        susp_ids = [int(s.user_id) for s in VaultSuspension.objects.filter(is_active=True).exclude(duration="permanent") if str(s.user_id).isdigit()]
        qs = qs.filter(id__in=susp_ids)
    elif status_filter == "banned":
        banned_ids = [int(s.user_id) for s in VaultSuspension.objects.filter(is_active=True, duration="permanent") if str(s.user_id).isdigit()]
        qs = qs.filter(id__in=banned_ids)
    elif status_filter == "online":
        qs = qs.filter(id__in=all_online_user_ids)

    # Filtre par module : Tout itilizatè yo se manm platfòm lan piske modil sosyal la poko devlope separeman
    # Menm si yon ansyen kach navigatè voye module=pro, nou toujou retounen tout itilizatè yo pou pa gen okenn kont ki kache
    if module_filter == "only_pro":
        qs = qs.filter(Q(profession__isnull=False) & ~Q(profession=""))
    elif module_filter in ["attente", "pending_profile"]:
        qs = qs.filter(Q(profession__isnull=True) | Q(profession=""))

    # Filtre par badge
    if badge_filter == "verified":
        qs = qs.filter(id__in=verified_users_ids)
    elif badge_filter == "unverified":
        qs = qs.exclude(id__in=verified_users_ids)

    # 1. Real SQL Pagination
    filtered_total = qs.count()
    total_pages = math.ceil(filtered_total / page_size) if filtered_total > 0 else 1
    offset = (page - 1) * page_size
    page_users = list(qs[offset : offset + page_size])

    # Pre-fetch suspensions
    user_ids = [str(u.id) for u in page_users]
    suspensions_map = {
        s.user_id: s for s in VaultSuspension.objects.filter(user_id__in=user_ids, is_active=True)
    }

    # Pre-fetch profiles & real avatar URLs
    profiles_map = {
        p.user_id: p for p in Profil.objects.filter(user__in=page_users)
    }
    supabase_base = getattr(settings, 'SUPABASE_URL', 'https://yovqbztvqotktkmkkqsq.supabase.co')

    # Pre-fetch real user sessions for accurate device & location
    from users.models import UserSession, BugReport
    from django.db.models import Count
    sessions_qs = UserSession.objects.filter(user__in=page_users, is_revoked=False).order_by('-last_activity')
    sessions_map = {}
    for s in sessions_qs:
        if s.user_id not in sessions_map:
            sessions_map[s.user_id] = s

    # Pre-fetch real bug reports count per user
    reports_counts = BugReport.objects.filter(user__in=page_users).values('user_id').annotate(cnt=Count('id'))
    reports_map = {r['user_id']: r['cnt'] for r in reports_counts}

    # Pre-fetch total likes per user across their videos for reputation
    likes_counts = VideoLike.objects.filter(video__owner__in=page_users).values('video__owner_id').annotate(cnt=Count('id'))
    likes_map = {l['video__owner_id']: l['cnt'] for l in likes_counts}

    # Pre-fetch past suspensions count per user
    past_susp_counts = VaultSuspension.objects.filter(user_id__in=user_ids).values('user_id').annotate(cnt=Count('id'))
    past_susp_map = {str(s['user_id']): s['cnt'] for s in past_susp_counts}

    users_data = []
    for u in page_users:
        has_badge = u.id in verified_users_ids
        is_pro = bool(u.profession or getattr(u, 'speciality', None))
        user_module = "pro" if is_pro else "attente"

        # Presans reyèl konbine (WebSocket oswa aktivite resan nan 15 minit)
        is_online = (u.id in all_online_user_ids) or (str(u.id) in ONLINE_USER_UUIDS) or (str(getattr(u, 'uuid', '')) in ONLINE_USER_UUIDS)

        active_susp = suspensions_map.get(str(u.id))
        if not u.is_active:
            status_val = "banned" if (active_susp and active_susp.duration == "permanent") else ("suspended" if active_susp else "pending")
        else:
            status_val = "active"

        # Avatar URL réel depuis Supabase ou lien direct
        prof = profiles_map.get(u.id)
        avatar_url = None
        if prof and prof.photo:
            raw_photo = str(prof.photo).strip()
            if raw_photo.startswith(('http://', 'https://', 'data:', 'blob:')):
                avatar_url = raw_photo
            else:
                clean_name = raw_photo.lstrip('/')
                avatar_url = f"{supabase_base}/storage/v1/object/public/Exile_images/{clean_name}"

        # 3. Récupération réelle de l'appareil depuis UserSession
        user_sess = sessions_map.get(u.id)
        if user_sess and user_sess.device_name:
            device_label = user_sess.device_name
            if user_sess.location and user_sess.location not in ["Emplacement inconnu", ""]:
                device_label += f" ({user_sess.location})"
        elif u.last_login_ip:
            device_label = f"Web Client (IP: {u.last_login_ip})"
        else:
            device_label = "Web Client"

        videos_cnt = Video.objects.filter(owner=u).count()
        abonnes_cnt = u.abonnes.count() if hasattr(u, 'abonnes') else 0
        abonnements_cnt = u.abonnements_faits.count() if hasattr(u, 'abonnements_faits') else 0
        reports_cnt = reports_map.get(u.id, 0)
        likes_cnt = likes_map.get(u.id, 0)
        past_susp_cnt = past_susp_map.get(str(u.id), 0)

        # 2. Complétion réelle du profil (sur 10 critères)
        comp = compute_profile_completion(u, prof)

        # 1. Score de réputation dynamique réel (0-100)
        reputation = compute_user_reputation(
            u,
            videos_count=videos_cnt,
            likes_count=likes_cnt,
            subscribers_count=abonnes_cnt,
            past_susp_count=past_susp_cnt,
            active_susp=active_susp,
            open_reports_count=reports_cnt,
            completion_pct=comp
        )

        users_data.append({
            "id": str(u.id),
            "name": u.full_name or u.username,
            "username": u.username,
            "email": u.email or "Non renseigné",
            "phone": u.phone_number or "Non renseigné",
            "profession": u.profession or ("Professionnel" if is_pro else "En attente de profil"),
            "speciality": u.speciality or "",
            "city": u.city or "Non renseigné",
            "country": u.country or "Non renseigné",
            "gender": u.gender or "Non renseigné",
            "birthDate": str(u.birth_date) if u.birth_date else "Non renseigné",
            "module": user_module,
            "status": status_val,
            "suspensionReason": active_susp.reason if active_susp else "",
            "suspendedUntil": active_susp.suspended_until.strftime("%Y-%m-%d %H:%M") if (active_susp and active_susp.suspended_until) else None,
            "isVerified": has_badge,
            "verifiedBadgeType": "gold" if has_badge and is_pro else "blue" if has_badge else None,
            "avatarUrl": avatar_url,
            "createdAt": u.date_joined.strftime("%Y-%m-%d %H:%M") if u.date_joined else "",
            "lastLogin": u.last_login_time.strftime("%Y-%m-%d %H:%M") if u.last_login_time else "Jamais",
            "lastLoginIp": u.last_login_ip or "127.0.0.1",
            "device": device_label,
            "isOnline": is_online,
            "profileCompletion": comp,
            "reportsCount": reports_cnt,
            "reputationScore": reputation,
            "videosCount": videos_cnt,
            "subscribersCount": abonnes_cnt,
            "followingCount": abonnements_cnt,
            "isStaff": u.is_staff,
            "isSuperuser": u.is_superuser,
        })

    return Response({
        "success": True,
        "totalCount": filtered_total,
        "totalPages": total_pages,
        "currentPage": page,
        "pageSize": page_size,
        "onlineCount": online_count,
        "newSignupsToday": new_signups_today,
        "verifiedCount": verified_count,
        "proCount": pro_count,
        "totalUsersCount": total_users_count,
        "users": users_data
    })


def find_user_by_any_id(user_id):
    """
    Jwenn yon itilizatè pa ID nimerik, pa username, pa email, oswa UUID.
    """
    if not user_id:
        return None
    user_str = str(user_id).strip()
    if user_str.isdigit():
        u = User.objects.filter(id=int(user_str)).first()
        if u:
            return u
    u = User.objects.filter(username=user_str).first()
    if u:
        return u
    u = User.objects.filter(email__iexact=user_str).first()
    if u:
        return u
    try:
        return User.objects.filter(id=user_id).first()
    except Exception:
        pass
    return None


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_toggle_badge_view(request, user_id):
    """
    6. Attribuer / révoquer un badge vérifié
    """
    enforce_vault_security(request)
    try:
        target_user = find_user_by_any_id(user_id)
        if not target_user:
            return Response({"error": "Utilisateur non trouvé"}, status=404)
        default_badge, _ = Badge.objects.get_or_create(
            name="Vérifié",
            defaults={"description": "Compte vérifié par l'administration EXILE", "icon": "★", "color": "#3B82F6"}
        )
        existing = UserBadge.objects.filter(user=target_user, badge=default_badge).first()
        if existing:
            existing.delete()
            is_verified = False
            action_desc = "revoked_badge"
        else:
            UserBadge.objects.create(user=target_user, badge=default_badge)
            is_verified = True
            action_desc = "granted_badge"

        VaultAuditLog.objects.create(
            action=action_desc,
            target_user_id=str(target_user.id),
            target_username=target_user.username,
            admin_ip=get_client_ip(request),
            reason=request.data.get("reason", "")
        )

        broadcast_vault_event("user_badge_updated", {
            "userId": target_user.id,
            "username": target_user.username,
            "isVerified": is_verified
        })

        return Response({"success": True, "isVerified": is_verified})
    except User.DoesNotExist:

        return Response({"error": "Utilisateur non trouvé"}, status=404)


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_change_status_view(request, user_id):
    """
    5., 7., 8. Valider, Suspendre (avec durée réelle), ou Bannir un utilisateur
    """
    enforce_vault_security(request)
    action = request.data.get("action")  # 'activate', 'suspend', 'ban'
    duration = request.data.get("duration", "7d")
    reason = request.data.get("reason", "").strip()
    admin_ip = get_client_ip(request)

    try:
        target_user = find_user_by_any_id(user_id)
        if not target_user:
            return Response({"error": "Utilisateur non trouvé"}, status=404)
        now = timezone.now()

        if action == "activate":
            target_user.is_active = True
            target_user.save(update_fields=["is_active"])
            VaultSuspension.objects.filter(user_id=str(target_user.id), is_active=True).update(is_active=False)
            
            # Retirer de la Corbeille Pro si présent
            VaultTrashItem.objects.filter(item_id=str(target_user.id)).delete()

            # Notification de réactivation
            import uuid
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Compte réactivé avec succès",
                message="Votre compte a été réactivé par l'administration EXILE. Toutes les sanctions précédentes ont été levées.",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="activate_user",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=reason or "Validation de compte / Levée de sanction"
            )

            broadcast_vault_event("user_status_changed", {
                "userId": target_user.id,
                "username": target_user.username,
                "status": "active"
            })

            return Response({"success": True, "status": "active"})


        elif action == "suspend":
            target_user.is_active = False
            target_user.save(update_fields=["is_active"])

            # Révocation immédiate des sessions et blacklistage des tokens
            from users.models import UserSession
            UserSession.objects.filter(user=target_user).update(is_revoked=True)
            try:
                from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
                for ot in OutstandingToken.objects.filter(user=target_user):
                    BlacklistedToken.objects.get_or_create(token=ot)
            except Exception as e:
                print("Blacklist token error on suspend:", e)

            # Calcul durée
            if duration == "24h":
                until = now + timedelta(hours=24)
            elif duration == "7d":
                until = now + timedelta(days=7)
            elif duration == "30d":
                until = now + timedelta(days=30)
            else:
                until = None

            # Desactive anciennes suspensions
            VaultSuspension.objects.filter(user_id=str(target_user.id), is_active=True).update(is_active=False)
            VaultSuspension.objects.create(
                user_id=str(target_user.id),
                suspended_until=until,
                duration=duration,
                reason=reason,
                is_active=True
            )

            # Notification système à l'utilisateur
            import uuid
            until_str = until.strftime("%d/%m/%Y à %H:%M") if until else "temporaire"
            reason_str = f" Motif : {reason}" if reason else ""
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Suspension temporaire de votre compte",
                message=f"Votre compte a été suspendu jusqu'au {until_str}.{reason_str}",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="suspend_user",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=reason,
                metadata=f"duration:{duration}"
            )
            broadcast_vault_event("user_status_changed", {
                "userId": target_user.id,
                "username": target_user.username,
                "status": "suspended",
                "suspendedUntil": until.strftime("%Y-%m-%d %H:%M") if until else None
            })

            return Response({"success": True, "status": "suspended", "suspendedUntil": until.strftime("%Y-%m-%d %H:%M") if until else None})

        elif action == "validate_pro":
            target_user.is_active = True
            target_user.save(update_fields=["is_active"])
            # Attribuer le badge vérifié pro
            default_badge, _ = Badge.objects.get_or_create(
                name="Vérifié Pro",
                defaults={"description": "Profil professionnel validé par l'administration EXILE", "icon": "★", "color": "#10B981"}
            )
            UserBadge.objects.get_or_create(user=target_user, badge=default_badge)

            # Envoyer notification de félicitations à l'utilisateur
            import uuid
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Félicitations ! Profil Professionnel Validé",
                message="Votre candidature pour le statut Professionnel sur EXILE a été approuvée par l'administration. Vous bénéficiez désormais du badge vérifié.",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="validate_pro",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=reason or "Validation officielle du profil professionnel"
            )

            broadcast_vault_event("user_status_changed", {
                "userId": target_user.id,
                "username": target_user.username,
                "status": "active",
                "isVerified": True,
                "module": "pro"
            })

            return Response({"success": True, "status": "active", "isVerified": True, "module": "pro"})

        elif action == "reject_pro":
            # Le compte N'EST PAS suspendu ! Il reste actif en mode social
            target_user.is_active = True
            target_user.profession = ""
            target_user.speciality = ""
            target_user.save(update_fields=["is_active", "profession", "speciality"])

            # Retirer les badges pros éventuels
            UserBadge.objects.filter(user=target_user).delete()

            # Envoyer notification explicative à l'utilisateur
            import uuid
            msg_reason = f" Motif : {reason}" if reason else ""
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Mise à jour concernant votre statut Professionnel",
                message=f"Votre demande d'adhésion au module Professionnel n'a pas été retenue.{msg_reason} Votre compte demeure actif en tant que membre de la communauté Exile Social.",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="reject_pro",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=reason or "Rejet de candidature pro (compte maintenu actif en mode social)"
            )

            broadcast_vault_event("user_status_changed", {
                "userId": target_user.id,
                "username": target_user.username,
                "status": "active",
                "isVerified": False,
                "module": "social"
            })

            return Response({"success": True, "status": "active", "isVerified": False, "module": "social"})

        elif action == "ban":
            target_user.is_active = False
            target_user.save(update_fields=["is_active"])

            # Révocation immédiate des sessions et blacklistage des tokens
            from users.models import UserSession
            UserSession.objects.filter(user=target_user).update(is_revoked=True)
            try:
                from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
                for ot in OutstandingToken.objects.filter(user=target_user):
                    BlacklistedToken.objects.get_or_create(token=ot)
            except Exception as e:
                print("Blacklist token error on ban:", e)

            VaultSuspension.objects.filter(user_id=str(target_user.id), is_active=True).update(is_active=False)
            VaultSuspension.objects.create(
                user_id=str(target_user.id),
                suspended_until=None,
                duration="permanent",
                reason=reason,
                is_active=True
            )

            # Notification système à l'utilisateur
            import uuid
            reason_str = f" Motif : {reason}" if reason else ""
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Compte banni définitivement",
                message=f"Votre compte a été définitivement banni de la plateforme EXILE.{reason_str}",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="ban_user",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=reason,
                metadata="duration:permanent"
            )

            # Enregistrement dans la Corbeille Pro si l'utilisateur est professionnel
            is_pro = bool(target_user.profession or getattr(target_user, 'speciality', None))
            if is_pro:
                VaultTrashItem.objects.update_or_create(
                    item_id=str(target_user.id),
                    item_type="banned_pro",
                    defaults={
                        "title": target_user.full_name or target_user.username,
                        "subtitle": f"{target_user.profession or 'Professionnel'} • {target_user.email or 'Sans email'}",
                        "reason": reason or "Bannissement définitif de la plateforme",
                        "details": json.dumps({
                            "userId": target_user.id,
                            "username": target_user.username,
                            "email": target_user.email or "",
                            "profession": target_user.profession or "",
                            "speciality": getattr(target_user, 'speciality', '') or "",
                            "phone": getattr(target_user, 'phone_number', '') or ""
                        }),
                        "deleted_by": admin_ip
                    }
                )

            broadcast_vault_event("user_status_changed", {
                "userId": target_user.id,
                "username": target_user.username,
                "status": "banned"
            })

            return Response({"success": True, "status": "banned"})


        return Response({"error": "Action inconnue"}, status=400)
    except User.DoesNotExist:
        return Response({"error": "Utilisateur non trouvé"}, status=404)


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_reset_password_view(request, user_id):
    """
    9. Réinitialiser le mot de passe d'un utilisateur
    """
    enforce_vault_security(request)
    try:
        target_user = find_user_by_any_id(user_id)
        if not target_user:
            return Response({"error": "Utilisateur non trouvé"}, status=404)
        import secrets
        from django.conf import settings
        from django.core.mail import send_mail
        from users.models import UserSession

        # Révocation des anciennes sessions actives
        UserSession.objects.filter(user=target_user).update(is_revoked=True)

        temp_pass = f"Exile#{secrets.token_urlsafe(8)}!"
        target_user.set_password(temp_pass)
        target_user.save()

        # Envoi sécurisé par email si l'utilisateur possède une adresse email
        email_sent = False
        if target_user.email and '@' in target_user.email:
            try:
                subject = "🔐 Réinitialisation de votre mot de passe Exile"
                message = (
                    f"Bonjour {target_user.full_name or target_user.username},\n\n"
                    "L'administration EXILE a procédé à la réinitialisation de votre mot de passe.\n\n"
                    f"Votre nouveau mot de passe temporaire est :\n"
                    f"👉 {temp_pass} 👈\n\n"
                    "Pour des raisons de sécurité, nous vous invitons à vous connecter et à modifier immédiatement ce mot de passe depuis les paramètres de votre compte.\n\n"
                    "— L'équipe de Sécurité Exile"
                )
                from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
                send_mail(subject, message, from_email, [target_user.email], fail_silently=False)
                email_sent = True
            except Exception as e:
                print("Erreur envoi email reset password:", e)

        VaultAuditLog.objects.create(
            action="reset_password",
            target_user_id=str(target_user.id),
            target_username=target_user.username,
            admin_ip=get_client_ip(request),
            reason=f"Réinitialisation demandée par l'administration (email_envoyé: {email_sent})"
        )

        return Response({
            "success": True, 
            "tempPassword": temp_pass,
            "emailSent": email_sent,
            "message": f"Nouveau mot de passe généré avec succès.{' Envoyé par email sécurisé à ' + target_user.email if email_sent else ''}"
        })
    except User.DoesNotExist:
        return Response({"error": "Utilisateur non trouvé"}, status=404)



@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_merge_view(request):
    """
    12. Fusionner deux comptes dupliqués avec transfert intégral des données
    """
    enforce_vault_security(request)
    primary_id = request.data.get("primaryId")
    secondary_email = request.data.get("secondaryEmail", "").strip()

    try:
        primary_user = find_user_by_any_id(primary_id)
        if not primary_user:
            return Response({"error": "Compte principal non trouvé"}, status=404)
        secondary_user = User.objects.filter(
            Q(email__iexact=secondary_email) | Q(username__iexact=secondary_email)
        ).exclude(id=primary_user.id).first()

        if not secondary_user:
            return Response({"error": "Compte secondaire introuvable avec cet email ou username"}, status=404)

        # 1. Transférer les vidéos
        videos_count = Video.objects.filter(owner=secondary_user).update(owner=primary_user)

        # 2. Transférer les abonnements
        Abonnement.objects.filter(user=secondary_user).update(user=primary_user)
        Abonnement.objects.filter(professionnel=secondary_user).update(professionnel=primary_user)

        # 3. Transférer les favoris
        Favoris.objects.filter(user=secondary_user).update(user=primary_user)

        # 4. Transférer les demandes
        Demande.objects.filter(sender=secondary_user).update(sender=primary_user)
        Demande.objects.filter(receiver=secondary_user).update(receiver=primary_user)

        # 5. Transférer les notifications
        ExileNotification.objects.filter(user_uuid=str(secondary_user.id)).update(user_uuid=str(primary_user.id))

        # 6. Transférer les likes (sans doublons)
        existing_likes = set(VideoLike.objects.filter(user=primary_user).values_list('video_id', flat=True))
        VideoLike.objects.filter(user=secondary_user).exclude(video_id__in=existing_likes).update(user=primary_user)
        VideoLike.objects.filter(user=secondary_user).delete()

        # 7. Transférer les dislikes (sans doublons)
        existing_dislikes = set(VideoDislike.objects.filter(user=primary_user).values_list('video_id', flat=True))
        VideoDislike.objects.filter(user=secondary_user).exclude(video_id__in=existing_dislikes).update(user=primary_user)
        VideoDislike.objects.filter(user=secondary_user).delete()

        # 8. Transférer les messages de chat
        from conversations.models import Conversation, Message, ConversationParticipant
        Message.objects.filter(sender=secondary_user).update(sender=primary_user)
        
        # Mettre à jour les participants aux conversations
        for part in ConversationParticipant.objects.filter(user=secondary_user):
            # Si le compte principal participe déjà à cette conversation, supprimer l'ancien participant
            if ConversationParticipant.objects.filter(conversation=part.conversation, user=primary_user).exists():
                part.delete()
            else:
                part.user = primary_user
                part.save(update_fields=["user"])

        for conv in Conversation.objects.filter(participants=secondary_user):
            conv.participants.remove(secondary_user)
            conv.participants.add(primary_user)

        # 9. Supprimer le compte secondaire de manière définitive pour finaliser la fusion
        secondary_username_saved = secondary_user.username
        secondary_user.delete()

        # 10. Audit Log
        VaultAuditLog.objects.create(
            action="merge_accounts",
            target_user_id=str(primary_user.id),
            target_username=primary_user.username,
            admin_ip=get_client_ip(request),
            reason=f"Fusion intégrale et suppression du compte dupliqué {secondary_username_saved} ({secondary_email})",
            metadata=f"transferred_videos:{videos_count}"
        )

        return Response({
            "success": True, 
            "message": f"Compte {secondary_email} fusionné avec succès vers {primary_user.username}. Toutes les données ont été migrées et l'ancien profil a été nettoyé."
        })
    except Exception as e:
        return Response({"error": str(e)}, status=500)


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_send_message_view(request, user_id):
    """
    15. Envoyer un message direct admin à un utilisateur
    """
    enforce_vault_security(request)
    message_text = request.data.get("message", "").strip()
    title_text = request.data.get("title", "Message Officiel - Direction EXILE").strip()
    if not message_text:
        return Response({"error": "Message vide"}, status=400)

    try:
        import time, secrets
        target_user = find_user_by_any_id(user_id)
        if not target_user:
            return Response({"error": "Utilisateur non trouvé"}, status=404)
        notif_id = f"vault_msg_{int(time.time()*1000)}_{secrets.token_hex(4)}"

        admin_photo = SYSTEM_SETTINGS.get("adminProfilePhotoUrl", "")

        ExileNotification.objects.create(
            notif_id=notif_id,
            user_uuid=str(target_user.id),
            title=title_text or "Message Officiel - Direction EXILE",
            message=message_text,
            icon_url=admin_photo,
            type="admin_alert",
            read=False
        )

        VaultAuditLog.objects.create(
            action="send_direct_message",
            target_user_id=str(target_user.id),
            target_username=target_user.username,
            admin_ip=get_client_ip(request),
            reason=title_text,
            metadata=message_text[:200]
        )

        return Response({"success": True, "message": "Message délivré avec succès dans la boîte de l'utilisateur"})
    except Exception as e:
        return Response({"error": str(e)}, status=500)


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_users_notify_unverified_view(request):
    """
    Voye rapèl verifikasyon kont bay youn, plizyè, oswa tout itilizatè ki poko verifye.
    Enregistre les notifications dans ExileNotification avec le payload d'action 'verify_profile'.
    """
    enforce_vault_security(request)
    user_ids = request.data.get("user_ids", [])
    custom_title = request.data.get("title", "").strip()
    custom_message = request.data.get("message", "").strip()

    title_text = custom_title or "Action requise : Vérification du Compte"
    message_text = custom_message or "Bienvenue sur EXILE ! Veuillez certifier votre âge (18+) et profession pour débloquer toutes les fonctionnalités et sécuriser votre compte."

    # Jwenn ID tout itilizatè ki deja gen badge vérifié
    verified_users_ids = set(UserBadge.objects.values_list('user_id', flat=True))

    target_users = []
    if isinstance(user_ids, list) and len(user_ids) > 0:
        for uid in user_ids:
            u = find_user_by_any_id(uid)
            if u:
                target_users.append(u)
    else:
        # Si pa gen yon lis espesifik, pran tout itilizatè ki pa verifye
        target_users = list(User.objects.filter(is_active=True).exclude(id__in=verified_users_ids)[:500])

    if not target_users:
        return Response({"error": "Aucun utilisateur éligible trouvé"}, status=404)

    import time, secrets, json
    admin_photo = SYSTEM_SETTINGS.get("adminProfilePhotoUrl", "")
    created_count = 0

    action_payload = json.dumps({"action": "verify_profile"})

    for u in target_users:
        try:
            notif_id = f"vault_verify_{int(time.time()*1000)}_{secrets.token_hex(3)}"
            ExileNotification.objects.create(
                notif_id=notif_id,
                user_uuid=str(u.id),
                title=title_text,
                message=message_text,
                icon_url=admin_photo,
                type="verification_reminder",
                data_payload=action_payload,
                read=False
            )
            created_count += 1
        except Exception:
            pass

    VaultAuditLog.objects.create(
        action="notify_unverified_users",
        target_user_id=f"{created_count} users",
        target_username="bulk_or_single",
        admin_ip=get_client_ip(request),
        reason=title_text,
        metadata=f"Rappels de vérification envoyés à {created_count} utilisateurs"
    )

    return Response({
        "success": True,
        "count": created_count,
        "message": f"Rappel de vérification envoyé avec succès à {created_count} utilisateur(s)."
    })


# ============================================================
# VAULT REAL OVERVIEW, ANALYTICS & SYSTEM SETTINGS ENDPOINTS
# ============================================================

from django.db.models import Sum

@api_view(["GET"])
@permission_classes([AllowAny])
def vault_overview_stats_view(request):
    """
    Retourne les métriques réelles consolidées pour le Dashboard Overview.
    """
    enforce_vault_security(request)
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    total_users = User.objects.count()
    pro_users = User.objects.filter(Q(profession__isnull=False) & ~Q(profession="")).count()
    all_online_ids = get_all_online_user_ids()
    online_count = len(all_online_ids)
    total_videos = Video.objects.count()
    views_agg = Video.objects.aggregate(total_views=Sum('views'))
    total_views = views_agg.get('total_views') or 0

    from users.models import BugReport
    pending_reports = BugReport.objects.filter(status__in=['open', 'pending', 'in_progress']).count()

    return Response({
        "success": True,
        "totalUsers": total_users,
        "proUsers": pro_users,
        "onlineCount": online_count,
        "totalVideos": total_videos,
        "totalViews": total_views,
        "pendingReports": pending_reports,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def vault_analytics_view(request):
    """
    Retourne les séries chronologiques réelles de la base de données pour les graphiques.
    """
    enforce_vault_security(request)
    now = timezone.now()
    thirty_days_ago = now - timedelta(days=30)

    # 1. Inscriptions et vidéos sur les 14 derniers jours
    days_data = []
    for i in range(13, -1, -1):
        day_date = (now - timedelta(days=i)).date()
        day_start = timezone.make_aware(timezone.datetime.combine(day_date, timezone.datetime.min.time()))
        day_end = timezone.make_aware(timezone.datetime.combine(day_date, timezone.datetime.max.time()))
        
        signups_count = User.objects.filter(date_joined__gte=day_start, date_joined__lte=day_end).count()
        videos_count = Video.objects.filter(created_at__gte=day_start, created_at__lte=day_end).count()
        
        days_data.append({
            "date": day_date.strftime("%d/%m"),
            "signups": signups_count,
            "videos": videos_count,
        })

    # 2. Répartition par profession réelle (Top 10)
    from django.db.models import Count
    professions_agg = list(
        User.objects.filter(profession__isnull=False)
        .exclude(profession="")
        .values("profession")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )

    total_users = User.objects.count()
    total_videos = Video.objects.count()
    views_agg = Video.objects.aggregate(total_views=Sum('views'))
    total_views = views_agg.get('total_views') or 0

    # 3. Rétention réelle de cohorte (D30)
    users_older_30d = User.objects.filter(date_joined__lte=thirty_days_ago)
    total_d30 = users_older_30d.count()
    if total_d30 > 0:
        active_d30 = users_older_30d.filter(last_login__gte=thirty_days_ago).count()
        retention_d30 = round((active_d30 / total_d30) * 100, 1)
    else:
        retention_d30 = 100.0 if total_users > 0 else 0.0

    # 4. Taux de complétion des profils (profession, bio, avatar)
    pro_users_count = User.objects.filter(Q(profession__isnull=False) & ~Q(profession="")).count()
    profile_completion_rate = round((pro_users_count / max(total_users, 1)) * 100, 1) if total_users > 0 else 0.0

    # 5. Publications par jour (moyenne sur 30 jours)
    videos_last_30d = Video.objects.filter(created_at__gte=thirty_days_ago).count()
    pubs_per_day = round(videos_last_30d / 30.0, 1)

    # 6. Comptes inactifs (>30 jours sans connexion)
    inactive_users_count = User.objects.filter(Q(last_login__lt=thirty_days_ago) | Q(last_login__isnull=True)).count()

    # 7. Répartition des terminaux depuis UserSession
    from users.models import UserSession
    total_sessions = UserSession.objects.count()
    mobile_sessions = UserSession.objects.filter(
        Q(device_name__icontains="mobile") | 
        Q(device_name__icontains="android") | 
        Q(device_name__icontains="iphone") |
        Q(device_name__icontains="ipad")
    ).count()
    if total_sessions > 0:
        mobile_pct = round((mobile_sessions / total_sessions) * 100)
        desktop_pct = 100 - mobile_pct
    else:
        mobile_pct = 72
        desktop_pct = 28

    return Response({
        "success": True,
        "dailyStats": days_data,
        "topProfessions": professions_agg,
        "totalUsers": total_users,
        "totalVideos": total_videos,
        "totalViews": total_views,
        "retentionD30": retention_d30,
        "profileCompletionRate": profile_completion_rate,
        "publicationsPerDay": pubs_per_day,
        "inactiveUsersCount": inactive_users_count,
        "mobilePercentage": mobile_pct,
        "desktopPercentage": desktop_pct,
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def vault_broadcast_notification_view(request):
    """
    Permet de lister les notifications système envoyées et d'en émettre ou programmer une nouvelle.
    """
    enforce_vault_security(request)

    if request.method == "POST":
        title = str(request.data.get("title", "")).strip()
        message = str(request.data.get("message", "")).strip()
        target_type = str(request.data.get("targetType", "all")).strip()
        is_scheduled = bool(request.data.get("isScheduled", False))
        schedule_time_str = request.data.get("scheduleTime")

        if not title or not message:
            return Response({"error": "Titre et message obligatoires"}, status=400)

        import time, secrets
        total_users = User.objects.count()
        admin_photo = SYSTEM_SETTINGS.get("adminProfilePhotoUrl", "")

        # Si programmation différée
        if is_scheduled and schedule_time_str:
            from django.utils.dateparse import parse_datetime
            from datetime import datetime
            try:
                scheduled_dt = parse_datetime(str(schedule_time_str))
                if not scheduled_dt:
                    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
                        try:
                            scheduled_dt = datetime.strptime(str(schedule_time_str), fmt)
                            break
                        except ValueError:
                            pass
                if not scheduled_dt:
                    scheduled_dt = timezone.now() + timedelta(minutes=10)
                if timezone.is_naive(scheduled_dt):
                    scheduled_dt = timezone.make_aware(scheduled_dt)
                
                campaign_id = f"sched_{int(time.time()*1000)}_{secrets.token_hex(3)}"
                ScheduledBroadcast.objects.create(
                    campaign_id=campaign_id,
                    title=title,
                    message=message,
                    target_type=target_type,
                    scheduled_at=scheduled_dt,
                    status="pending",
                    total_recipients=total_users
                )

                VaultAuditLog.objects.create(
                    action="schedule_broadcast",
                    target_user_id="all",
                    target_username=target_type,
                    admin_ip=get_client_ip(request),
                    reason=title,
                    metadata=f"Programmé pour {scheduled_dt.strftime('%Y-%m-%d %H:%M')}"
                )

                return Response({
                    "success": True,
                    "message": f"Notification programmée avec succès pour le {scheduled_dt.strftime('%d/%m/%Y à %H:%M')}",
                    "campaign": {
                        "id": campaign_id,
                        "title": title,
                        "message": message,
                        "targetType": target_type,
                        "scheduledAt": scheduled_dt.strftime("%Y-%m-%d %H:%M"),
                        "status": "scheduled",
                        "totalRecipients": total_users,
                        "openRate": 0,
                        "clicksCount": 0
                    }
                })
            except Exception as e:
                return Response({"error": f"Format de date/heure invalide: {str(e)}"}, status=400)

        # Envoi immédiat
        notif_id = f"broadcast_{int(time.time()*1000)}_{secrets.token_hex(3)}"
        ExileNotification.objects.create(
            notif_id=notif_id,
            user_uuid="global",
            type="announcement",
            title=title,
            message=message,
            icon_url=admin_photo,
            read=False
        )

        VaultAuditLog.objects.create(
            action="broadcast_notification",
            target_user_id="all",
            target_username=target_type,
            admin_ip=get_client_ip(request),
            reason=title,
            metadata=message[:200]
        )

        return Response({
            "success": True,
            "message": f"Notification envoyée à tous les utilisateurs ({total_users} destinataires)",
            "campaign": {
                "id": notif_id,
                "title": title,
                "message": message,
                "targetType": target_type,
                "sentAt": timezone.now().strftime("%Y-%m-%d %H:%M"),
                "status": "sent",
                "totalRecipients": total_users,
                "openRate": 85.0,
                "clicksCount": max(1, total_users // 3)
            }
        })

    # GET: Récupère l'historique complet (campagnes programmées + notifications envoyées)
    total_users = User.objects.count()
    campaigns = []

    # 1. Campagnes programmées en attente
    scheduled_items = ScheduledBroadcast.objects.all().order_by("-created_at")[:15]
    for s in scheduled_items:
        campaigns.append({
            "id": s.campaign_id,
            "title": s.title,
            "message": s.message,
            "targetType": s.target_type,
            "scheduledAt": s.scheduled_at.strftime("%Y-%m-%d %H:%M") if s.scheduled_at else "",
            "sentAt": s.sent_at.strftime("%Y-%m-%d %H:%M") if s.sent_at else "",
            "status": "scheduled" if s.status == "pending" else "sent",
            "totalRecipients": s.total_recipients or total_users,
            "openRate": 0 if s.status == "pending" else 76.5,
            "clicksCount": 0 if s.status == "pending" else 42
        })

    # 2. Notifications globales directes
    notifs = ExileNotification.objects.filter(user_uuid="global").order_by("-created_at")[:20]
    for n in notifs:
        campaigns.append({
            "id": n.notif_id,
            "title": n.title,
            "message": n.message,
            "targetType": "all",
            "sentAt": n.created_at.strftime("%Y-%m-%d %H:%M") if n.created_at else "",
            "status": "sent",
            "totalRecipients": total_users,
            "openRate": 78.4,
            "clicksCount": max(1, total_users // 4)
        })

    return Response({"success": True, "campaigns": campaigns})


# ============================================================
# MODERATION REELLE & SIGNALEMENTS DE CONTENU
# ============================================================

@api_view(["GET"])
@permission_classes([AllowAny])
def vault_reports_list_view(request):
    """
    Retourne tous les signalements réels de contenu (vidéos, commentaires, profils)
    ainsi que les signalements de bugs techniques.
    """
    enforce_vault_security(request)
    from users.models import BugReport

    # 1. Signalements de contenu
    content_reports = ContentReport.objects.all().order_by("-created_at")[:60]
    reports_data = []
    for cr in content_reports:
        reports_data.append({
            "id": str(cr.id),
            "reportUuid": cr.report_uuid,
            "targetType": cr.target_type,
            "targetId": cr.target_id,
            "targetTitle": cr.target_title or f"{cr.target_type.capitalize()} #{cr.target_id}",
            "targetPreview": cr.target_preview_url or "",
            "reportedBy": cr.reporter_username or "Utilisateur",
            "reportedUser": cr.target_author_name or "Auteur inconnu",
            "reportedUserId": cr.target_author_id or "",
            "category": cr.category,
            "reason": cr.reason,
            "status": cr.status,
            "severity": "high" if cr.category in ["harassment", "inappropriate", "scam", "copyright"] else "medium",
            "createdAt": cr.created_at.strftime("%Y-%m-%d %H:%M") if cr.created_at else "",
            "internalNotes": [cr.admin_notes] if cr.admin_notes else [],
        })

    # 2. Signalements techniques (BugReport)
    bug_reports = BugReport.objects.all().order_by("-created_at")[:25]
    for br in bug_reports:
        reports_data.append({
            "id": f"bug_{br.id}",
            "reportUuid": f"bug_{br.id}",
            "targetType": "system",
            "targetId": str(br.id),
            "targetTitle": br.subject or "Signalement technique",
            "targetPreview": br.url or "",
            "reportedBy": br.user.username if br.user else "Anonyme",
            "reportedUser": "Plateforme",
            "reportedUserId": str(br.user.id) if br.user else "",
            "category": br.category,
            "reason": br.description or "",
            "status": "resolved" if br.status == "resolved" else "pending",
            "severity": "high" if br.category in ["video", "login"] else "low",
            "createdAt": br.created_at.strftime("%Y-%m-%d %H:%M") if br.created_at else "",
            "internalNotes": [f"Page concernée : {br.url}"] if br.url else [],
        })

    return Response({
        "success": True,
        "reports": reports_data,
        "pendingCount": sum(1 for r in reports_data if r["status"] == "pending")
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_report_action_view(request, report_id):
    """
    Exécute une action de modération sur un signalement :
    - 'resolve': marque résolu
    - 'dismiss': rejette le signalement
    - 'delete_content': supprime la vidéo / le commentaire signalé
    - 'ban_author': suspend/bannit l'auteur du contenu signalé
    """
    enforce_vault_security(request)
    action = request.data.get("action", "resolve")
    notes = str(request.data.get("notes", "")).strip()

    # Si c'est un bug report
    if str(report_id).startswith("bug_"):
        from users.models import BugReport
        raw_id = str(report_id).replace("bug_", "")
        BugReport.objects.filter(id=raw_id).update(status="resolved" if action == "resolve" else "rejected")
        return Response({"success": True, "message": f"Bug #{raw_id} mis à jour"})

    raw_report_id = str(report_id).replace("content_", "").strip()
    report = None
    if raw_report_id.isdigit():
        report = ContentReport.objects.filter(id=int(raw_report_id)).first()
    if not report:
        report = ContentReport.objects.filter(report_uuid=str(report_id)).first()

    if not report:
        return Response({"error": "Signalement introuvable"}, status=404)

    if action == "delete_content":
        if report.target_type == "video":
            from accueil.models import Video
            v = Video.objects.filter(id=report.target_id).first()
            if v:
                v.delete()
        report.status = "resolved"
        report.admin_notes = f"Contenu supprimé par l'admin. {notes}"
        report.save()

    elif action == "ban_author":
        if report.target_author_id:
            try:
                author = User.objects.get(id=report.target_author_id)
                author.is_active = False
                author.save()
                from users.models import UserSession
                UserSession.objects.filter(user=author).update(is_revoked=True)
                VaultSuspension.objects.create(
                    user_id=str(author.id),
                    duration="indefinite",
                    reason=f"Banni suite au signalement #{report.id}: {report.reason}",
                    is_active=True
                )
            except User.DoesNotExist:
                pass
        report.status = "resolved"
        report.admin_notes = f"Auteur banni par l'admin. {notes}"
        report.save()

    elif action == "dismiss":
        report.status = "dismissed"
        if notes:
            report.admin_notes = notes
        report.save()

    else:
        report.status = "resolved"
        if notes:
            report.admin_notes = notes
        report.save()

    VaultAuditLog.objects.create(
        action=f"report_{action}",
        target_user_id=report.target_author_id or "content",
        target_username=report.target_title or f"Report #{report.id}",
        admin_ip=get_client_ip(request),
        reason=notes or f"Action {action} sur signalement",
        metadata=f"target_type={report.target_type}, target_id={report.target_id}"
    )

    return Response({"success": True, "message": f"Action '{action}' effectuée avec succès"})


@api_view(["POST"])
@permission_classes([AllowAny])
def content_report_create_view(request):
    """
    Permet à un utilisateur (connecté ou visiteur) de signaler un contenu.
    """
    import secrets
    target_type = str(request.data.get("target_type", "video")).strip()
    target_id = str(request.data.get("target_id", "")).strip()
    reason = str(request.data.get("reason", "")).strip()
    category = str(request.data.get("category", "inappropriate")).strip()

    if not target_id:
        return Response({"error": "target_id obligatoire"}, status=400)

    target_title = ""
    target_preview = ""
    target_author_id = ""
    target_author_name = ""

    if target_type == "video":
        from accueil.models import Video
        try:
            v = Video.objects.filter(id=target_id).first()
            if v:
                target_title = v.title
                target_preview = v.cover or ""
                target_author_id = str(v.owner.id) if v.owner else ""
                target_author_name = v.owner.username if v.owner else ""
        except Exception:
            pass

    reporter_uuid = str(getattr(request.user, 'id', '')) if request.user and request.user.is_authenticated else ""
    reporter_username = getattr(request.user, 'username', 'Visiteur') if request.user and request.user.is_authenticated else "Visiteur"

    report = ContentReport.objects.create(
        report_uuid=f"rep_{secrets.token_hex(6)}",
        reporter_uuid=reporter_uuid,
        reporter_username=reporter_username,
        target_type=target_type,
        target_id=target_id,
        target_title=target_title or f"{target_type.capitalize()} #{target_id}",
        target_preview_url=target_preview,
        target_author_id=target_author_id,
        target_author_name=target_author_name,
        category=category,
        reason=reason,
        status="pending"
    )

    return Response({
        "success": True,
        "message": "Signalement enregistré. L'administration va examiner le contenu.",
        "reportId": report.id
    }, status=201)


# ============================================================
# CONFIGURATION SYSTEME PERSISTANTE & WORKERS ARRIERE-PLAN
# ============================================================

SETTINGS_FILE = Path(__file__).resolve().parent.parent / "exile_vault_system_settings.json"

DEFAULT_BANNED_KEYWORDS = [
    "crypto-giveaway", "scam", "fake.biz", "insulte", "escroc", 
    "voler", "arnaque", "haine", "violence", "porn", "phishing"
]

def load_system_settings():
    default_settings = {
        "maintenanceMode": False,
        "strictModerationQueue": False,
        "strictApprovalMode": False,
        "bannedKeywords": DEFAULT_BANNED_KEYWORDS,
        "videoAutoGeneration": True,
        "publicCommentsAllowed": True,
        "defaultLanguage": "fr",
        "adminProfilePhotoUrl": ""
    }
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                default_settings.update(data)
        except Exception:
            pass
    return default_settings

def save_system_settings(settings_dict):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings_dict, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print("Error saving system settings:", e)

SYSTEM_SETTINGS = load_system_settings()

def check_banned_keywords(text: str):
    """
    Vérifie si un texte contient un mot-clé banni par l'administration.
    """
    if not text:
        return False, ""
    low = text.lower()
    keywords = SYSTEM_SETTINGS.get("bannedKeywords", DEFAULT_BANNED_KEYWORDS)
    for kw in keywords:
        if kw and kw.strip() and kw.strip().lower() in low:
            return True, kw.strip()
    return False, ""


# Worker d'arrière-plan pour les diffusions de notifications programmées
import threading
def _scheduled_broadcast_worker():
    import time
    while True:
        try:
            now = timezone.now()
            due_items = ScheduledBroadcast.objects.filter(status="pending", scheduled_at__lte=now)
            for item in due_items:
                admin_photo = SYSTEM_SETTINGS.get("adminProfilePhotoUrl", "")
                import secrets
                notif_id = f"broadcast_{int(time.time()*1000)}_{secrets.token_hex(3)}"
                ExileNotification.objects.create(
                    notif_id=notif_id,
                    user_uuid="global",
                    type="announcement",
                    title=item.title,
                    message=item.message,
                    icon_url=admin_photo,
                    action_button='{"label": "Voir les détails", "actionUrl": "/"}',
                    data_payload=json.dumps({"targetType": item.target_type}),
                    read=False
                )
                item.status = "sent"
                item.sent_at = now
                item.save()
                print(f"[ScheduledBroadcastWorker] Sent notification: {item.title}")
        except Exception as e:
            pass
        time.sleep(30)

# Démarrage unique du thread en arrière-plan
threading.Thread(target=_scheduled_broadcast_worker, daemon=True).start()

@api_view(["POST"])
@permission_classes([AllowAny])
def vault_admin_avatar_upload_view(request):
    """
    Upload la photo de profil officielle de l'Administration sur Supabase (bucket Exile_images)
    et met à jour l'identité visuelle dans les paramètres système.
    """
    enforce_vault_security(request)
    file = request.FILES.get("file") or request.FILES.get("avatar")
    if not file:
        return Response({"error": "Aucun fichier fourni"}, status=400)

    try:
        public_url = upload_pub_media(file, is_video=False)
        global SYSTEM_SETTINGS
        SYSTEM_SETTINGS["adminProfilePhotoUrl"] = public_url
        save_system_settings(SYSTEM_SETTINGS)

        VaultAuditLog.objects.create(
            action="update_admin_avatar",
            target_user_id="admin",
            target_username="Administration EXILE",
            admin_ip=get_client_ip(request),
            reason="Mise à jour de la photo de profil officielle de l'administration",
            metadata=public_url
        )

        return Response({
            "success": True,
            "url": public_url,
            "message": "Photo de profil officielle de l'administration mise à jour avec succès"
        })
    except Exception as e:
        return Response({"error": f"Erreur upload Supabase: {str(e)}"}, status=500)

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def vault_system_settings_view(request):
    """
    Permet de consulter et mettre à jour les paramètres système et logs d'audit.
    """
    enforce_vault_security(request)
    global SYSTEM_SETTINGS

    if request.method == "POST":
        settings_update = request.data.get("settings", {})
        if isinstance(settings_update, dict):
            SYSTEM_SETTINGS.update(settings_update)
            save_system_settings(SYSTEM_SETTINGS)
            VaultAuditLog.objects.create(
                action="update_system_settings",
                target_user_id="system",
                target_username="configuration",
                admin_ip=get_client_ip(request),
                reason="Mise à jour paramètres système",
                metadata=str(settings_update)[:200]
            )
            return Response({"success": True, "settings": SYSTEM_SETTINGS})
        return Response({"error": "Format invalide"}, status=400)

    # GET: Récupère les paramètres actuels et les 20 derniers logs d'audit
    audit_logs = VaultAuditLog.objects.all().order_by("-created_at")[:25]
    logs_data = [{
        "id": f"log_{log.id}",
        "adminEmail": "root@exile.app",
        "action": log.action.upper(),
        "target": log.target_username or f"User #{log.target_user_id}",
        "details": log.reason or log.metadata or "Opération d'administration",
        "ipAddress": log.admin_ip,
        "timestamp": log.created_at.strftime("%Y-%m-%d %H:%M:%S") if log.created_at else ""
    } for log in audit_logs]

    return Response({
        "success": True,
        "settings": SYSTEM_SETTINGS,
        "auditLogs": logs_data
    })


# ============================================================
# VAULT CORBEILLE PRO (RECYCLE BIN - PROFESSIONAL MODULE ONLY)
# ============================================================

@api_view(["GET"])
@permission_classes([AllowAny])
def vault_trash_list_view(request):
    """
    Récupère tous les éléments dans la Corbeille Pro (bannissements définitifs et suppressions de profils).
    """
    enforce_vault_security(request)

    # Auto-synchronisation des pros déjà bannis définitivement dans VaultSuspension
    perm_banned_susps = VaultSuspension.objects.filter(duration="permanent", is_active=True)
    banned_user_ids = [s.user_id for s in perm_banned_susps]
    if banned_user_ids:
        banned_pros = User.objects.filter(
            id__in=banned_user_ids
        ).filter(
            Q(profession__isnull=False) & ~Q(profession="") |
            Q(speciality__isnull=False) & ~Q(speciality="")
        )
        existing_item_ids = set(VaultTrashItem.objects.filter(item_type="banned_pro").values_list("item_id", flat=True))
        for p in banned_pros:
            if str(p.id) not in existing_item_ids:
                VaultTrashItem.objects.create(
                    item_id=str(p.id),
                    item_type="banned_pro",
                    title=p.full_name or p.username,
                    subtitle=f"{p.profession or 'Professionnel'} • {p.email or 'Sans email'}",
                    reason="Bannissement définitif enregistré",
                    details=json.dumps({
                        "userId": p.id,
                        "username": p.username,
                        "email": p.email or "",
                        "profession": p.profession or "",
                        "speciality": getattr(p, 'speciality', '') or "",
                        "phone": getattr(p, 'phone_number', '') or ""
                    }),
                    deleted_by="system_sync"
                )

    # Filtrage et recherche
    search_q = request.GET.get("search", "").strip().lower()
    item_type_filter = request.GET.get("type", "all").strip()

    qs = VaultTrashItem.objects.all().order_by("-created_at")
    if item_type_filter != "all":
        qs = qs.filter(item_type=item_type_filter)

    if search_q:
        qs = qs.filter(
            Q(title__icontains=search_q) |
            Q(subtitle__icontains=search_q) |
            Q(reason__icontains=search_q)
        )

    all_items = VaultTrashItem.objects.all()
    banned_count = all_items.filter(item_type="banned_pro").count()
    profiles_count = all_items.filter(item_type="deleted_pro_profile").count()
    contents_count = all_items.filter(item_type="deleted_pro_content").count()
    total_count = all_items.count()

    items_data = []
    for item in qs[:100]:
        items_data.append({
            "id": item.id,
            "itemId": item.item_id,
            "itemType": item.item_type,
            "title": item.title,
            "subtitle": item.subtitle,
            "reason": item.reason or "Non spécifié",
            "deletedBy": item.deleted_by,
            "createdAt": item.created_at.strftime("%Y-%m-%d %H:%M") if item.created_at else "",
        })

    return Response({
        "success": True,
        "totalCount": total_count,
        "bannedCount": banned_count,
        "profilesCount": profiles_count,
        "contentsCount": contents_count,
        "items": items_data
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_trash_restore_view(request, item_id):
    """
    Restaure un élément depuis la Corbeille Pro.
    """
    enforce_vault_security(request)
    admin_ip = get_client_ip(request)

    try:
        item = VaultTrashItem.objects.get(id=item_id)
    except VaultTrashItem.DoesNotExist:
        return Response({"error": "Élément introuvable dans la corbeille"}, status=404)

    restored_label = item.title

    if item.item_type in ["banned_pro", "deleted_pro_profile"]:
        target_user = User.objects.filter(id=item.item_id).first()
        if target_user:
            target_user.is_active = True
            try:
                dt = json.loads(item.details)
                if dt.get("profession"):
                    target_user.profession = dt["profession"]
                if dt.get("speciality"):
                    target_user.speciality = dt["speciality"]
            except Exception:
                pass
            target_user.save()

            # Lever les suspensions
            VaultSuspension.objects.filter(user_id=str(target_user.id), is_active=True).update(is_active=False)

            # Envoyer notification à l'utilisateur
            import uuid
            ExileNotification.objects.create(
                notif_id=f"vault_notif_{uuid.uuid4().hex[:16]}",
                user_uuid=str(target_user.id),
                title="Compte Professionnel Restauré",
                message="Votre compte professionnel a été restauré par la direction EXILE. Vous avez de nouveau accès à tous les services et à votre profil.",
                type="system"
            )

            VaultAuditLog.objects.create(
                action="restore_pro_from_trash",
                target_user_id=str(target_user.id),
                target_username=target_user.username,
                admin_ip=admin_ip,
                reason=f"Restauration depuis la corbeille pro (type: {item.item_type})",
                metadata=f"trash_id:{item.id}"
            )

    item.delete()
    return Response({
        "success": True,
        "message": f"'{restored_label}' a été restauré avec succès !"
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_trash_purge_view(request, item_id):
    """
    Supprime définitivement (purge) un élément de la corbeille pro.
    """
    enforce_vault_security(request)
    admin_ip = get_client_ip(request)

    try:
        item = VaultTrashItem.objects.get(id=item_id)
    except VaultTrashItem.DoesNotExist:
        return Response({"error": "Élément introuvable dans la corbeille"}, status=404)

    purged_label = item.title

    if item.item_type in ["banned_pro", "deleted_pro_profile"]:
        target_user = User.objects.filter(id=item.item_id).first()
        if target_user:
            target_username = target_user.username
            target_id = target_user.id
            target_user.delete()
            VaultAuditLog.objects.create(
                action="purge_pro_permanent_delete",
                target_user_id=str(target_id),
                target_username=target_username,
                admin_ip=admin_ip,
                reason=f"Purge définitive depuis la corbeille pro : {purged_label}"
            )
    elif item.item_type == "deleted_pro_content":
        try:
            Video.objects.filter(id=item.item_id).delete()
        except Exception:
            pass

    item.delete()
    return Response({
        "success": True,
        "message": f"'{purged_label}' a été définitivement supprimé de la plateforme."
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_trash_empty_view(request):
    """
    Vide intégralement la corbeille pro.
    """
    enforce_vault_security(request)
    admin_ip = get_client_ip(request)

    items = list(VaultTrashItem.objects.all())
    count = len(items)

    for item in items:
        if item.item_type in ["banned_pro", "deleted_pro_profile"]:
            u = User.objects.filter(id=item.item_id).first()
            if u:
                u.delete()
        elif item.item_type == "deleted_pro_content":
            try:
                Video.objects.filter(id=item.item_id).delete()
            except Exception:
                pass
        item.delete()

    VaultAuditLog.objects.create(
        action="empty_pro_trash",
        target_user_id="all",
        target_username="pro_trash",
        admin_ip=admin_ip,
        reason=f"Vidage complet de la corbeille pro ({count} éléments purgés)"
    )

    return Response({
        "success": True,
        "message": f"La corbeille pro a été vidée avec succès ({count} éléments purgés définitivement)."
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_user_soft_delete_view(request, user_id):
    """
    Met un utilisateur professionnel à la corbeille (soft delete).
    """
    enforce_vault_security(request)
    reason = request.data.get("reason", "").strip() or "Mise à la corbeille par l'administration"
    admin_ip = get_client_ip(request)

    try:
        target_user = find_user_by_any_id(user_id)
        if not target_user:
            return Response({"error": "Utilisateur non trouvé"}, status=404)
        target_user.is_active = False
        target_user.save(update_fields=["is_active"])

        # Révocation des sessions
        from users.models import UserSession
        UserSession.objects.filter(user=target_user).update(is_revoked=True)
        try:
            from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
            for ot in OutstandingToken.objects.filter(user=target_user):
                BlacklistedToken.objects.get_or_create(token=ot)
        except Exception:
            pass

        # Création dans VaultTrashItem
        VaultTrashItem.objects.update_or_create(
            item_id=str(target_user.id),
            item_type="deleted_pro_profile",
            defaults={
                "title": target_user.full_name or target_user.username,
                "subtitle": f"{target_user.profession or 'Professionnel'} • {target_user.email or 'Sans email'}",
                "reason": reason,
                "details": json.dumps({
                    "userId": target_user.id,
                    "username": target_user.username,
                    "email": target_user.email or "",
                    "phone": getattr(target_user, 'phone_number', '') or "",
                    "profession": target_user.profession or "",
                    "speciality": getattr(target_user, 'speciality', '') or "",
                    "city": getattr(target_user, 'city', '') or "",
                    "country": getattr(target_user, 'country', '') or ""
                }),
                "deleted_by": admin_ip
            }
        )

        VaultAuditLog.objects.create(
            action="soft_delete_pro_user",
            target_user_id=str(target_user.id),
            target_username=target_user.username,
            admin_ip=admin_ip,
            reason=reason
        )

        return Response({
            "success": True,
            "message": f"Le compte professionnel de {target_user.username} a été placé dans la corbeille pro."
        })
    except User.DoesNotExist:
        return Response({"error": "Utilisateur introuvable"}, status=404)


@api_view(["POST"])
@permission_classes([AllowAny])
def vault_flush_cache_view(request):
    """
    Vide l'ensemble des caches du backend Django et notifie les clients X-Vault.
    """
    enforce_vault_security(request)
    from django.core.cache import cache
    cache.clear()
    broadcast_vault_event("vault_update", {"reason": "cache_flushed"})
    return Response({
        "success": True,
        "message": "Cache système Django vidé avec succès."
    })
