
from pathlib import Path
import json
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .services.supabase_service import upload_video, get_signed_url, upload_pub_media
from .models import PubliciteCampagne, ExileNotification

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
