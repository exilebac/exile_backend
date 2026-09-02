
from pathlib import Path
import json
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .services.supabase_service import upload_video, get_signed_url
from .models import PubliciteCampagne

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
                for item in campaigns:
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
                with open(ADS_FILE, "w", encoding="utf-8") as f:
                    json.dump(campaigns, f, ensure_ascii=False, indent=2)

                return Response({"success": True, "count": len(campaigns)})
            except Exception as e:
                return Response({"success": False, "error": str(e)}, status=500)
        return Response({"error": "campaigns must be a list"}, status=400)

    # GET: retourner la liste depuis la base de données
    try:
        db_ads = PubliciteCampagne.objects.all()
        if db_ads.exists():
            return Response([serialize_ad(c) for c in db_ads])
    except Exception:
        pass

    # Fallback fichier JSON si la DB est vide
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
    """
    ad_id = request.data.get("ad_id")
    if not ad_id:
        return Response({"error": "ad_id requis"}, status=400)

    if ADS_FILE.exists():
        try:
            with open(ADS_FILE, "r", encoding="utf-8") as f:
                ads = json.load(f)
            if isinstance(ads, list):
                for a in ads:
                    if a.get("id") == ad_id:
                        a["clicks"] = a.get("clicks", 0) + 1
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
    """
    if request.method == "POST":
        inquiry = request.data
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
            return Response({"success": True})
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    if INQUIRIES_FILE.exists():
        try:
            with open(INQUIRIES_FILE, "r", encoding="utf-8") as f:
                return Response(json.load(f))
        except Exception:
            return Response([])
    return Response([])

NOTIFICATIONS_FILE = Path(__file__).resolve().parent.parent / "exile_shared_notifications.json"

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def pub_notifications_view(request):
    """
    Enregistre et synchronise les notifications publicitaires (toutes sortes de notifications PUB).
    """
    if request.method == "POST":
        notif = request.data.get("notification", request.data)
        existing = []
        if NOTIFICATIONS_FILE.exists():
            try:
                with open(NOTIFICATIONS_FILE, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = []
        existing.insert(0, notif)
        try:
            with open(NOTIFICATIONS_FILE, "w", encoding="utf-8") as f:
                json.dump(existing[:100], f, ensure_ascii=False, indent=2)
            return Response({"success": True})
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    # GET
    if NOTIFICATIONS_FILE.exists():
        try:
            with open(NOTIFICATIONS_FILE, "r", encoding="utf-8") as f:
                return Response(json.load(f))
        except Exception:
            return Response([])
    return Response([])

@api_view(["POST"])
def upload_video_view(request):
    file = request.FILES["video"]
    filename = file.name
    upload_video(file, filename)
    signed_url = get_signed_url(filename)
    return Response({"signed_url": signed_url})
