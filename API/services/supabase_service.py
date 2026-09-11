from supabase import create_client
from django.conf import settings
import mimetypes
import os
import uuid
import unicodedata
import re

def sanitize_key(name: str, max_len: int = 40) -> str:
    """Nettoie une chaîne pour qu'elle contienne uniquement des caractères ASCII valides pour S3/Supabase."""
    normalized = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode('ascii')
    cleaned = re.sub(r'[^a-zA-Z0-9_-]', '_', normalized)
    cleaned = re.sub(r'_+', '_', cleaned).strip('_')
    return (cleaned[:max_len] if cleaned else 'file')


# ============================================================
# CONNEXION SUPABASE
# ============================================================

supabase = None
supabase_url = getattr(settings, "SUPABASE_URL", "")
supabase_key = getattr(settings, "SUPABASE_KEY", "")

if supabase_url and supabase_key:
    try:
        supabase = create_client(
            supabase_url,
            supabase_key,
        )
    except Exception as e:
        print(f"Avertissement connexion Supabase: {e}")


# ============================================================
# UPLOAD VIDÉO
# ============================================================

def upload_video(file, filename=None):
    """
    Upload une vidéo dans le bucket Exile_videos.

    Le nom final est rendu unique afin d'éviter les erreurs
    Supabase 409 Duplicate et 400 InvalidKey.
    """

    try:
        file_content = file.read()

        if not file_content:
            raise ValueError("Le fichier vidéo est vide.")

        if filename:
            original_name = os.path.basename(filename)
        else:
            original_name = os.path.basename(
                getattr(file, "name", "video.mp4")
            )

        name, extension = os.path.splitext(original_name)

        if not extension:
            extension = ".mp4"

        # Nettoyage strict ASCII
        safe_name = sanitize_key(name)
        unique_id = uuid.uuid4().hex

        final_filename = (
            f"{safe_name}_{unique_id}{extension.lower()}"
        )

        # ----------------------------------------------------
        # Déterminer le MIME type
        # ----------------------------------------------------

        content_type = getattr(file, "content_type", None)

        if not content_type:
            content_type, _ = mimetypes.guess_type(
                final_filename
            )

        if not content_type:
            content_type = "video/mp4"

        # ----------------------------------------------------
        # Upload Supabase
        # ----------------------------------------------------

        print(
            f"Upload vidéo Supabase: {final_filename}"
        )

        if not supabase:
            raise ValueError("Le client Supabase n'est pas initialisé (vérifiez SUPABASE_URL et SUPABASE_KEY).")

        response = (
            supabase
            .storage
            .from_("Exile_videos")
            .upload(
                final_filename,
                file_content,
                {
                    "content-type": content_type,
                    "cache-control": "31536000, immutable",
                    "upsert": "false",
                },
            )
        )

        print(
            f"Vidéo uploadée avec succès: {final_filename}"
        )

        # ----------------------------------------------------
        # Retourner aussi le vrai nom du fichier
        # ----------------------------------------------------

        return {
            "response": response,
            "filename": final_filename,
        }

    except Exception as e:
        print(
            f"Erreur upload vidéo Supabase: {e}"
        )
        raise


# ============================================================
# UPLOAD IMAGE / FICHIER
# ============================================================

def upload_file(file, filename=None):
    """
    Upload une image dans Exile_images.
    """

    try:
        file_content = file.read()

        if not file_content:
            raise ValueError("Le fichier est vide.")

        if filename:
            original_name = os.path.basename(filename)
        else:
            original_name = os.path.basename(
                getattr(file, "name", "image")
            )

        name, extension = os.path.splitext(original_name)

        safe_name = sanitize_key(name)
        unique_id = uuid.uuid4().hex

        final_filename = (
            f"{safe_name}_{unique_id}{extension.lower()}"
        )

        content_type = getattr(file, "content_type", None)

        if not content_type:
            content_type, _ = mimetypes.guess_type(
                final_filename
            )

        if not content_type:
            content_type = "application/octet-stream"

        if not supabase:
            raise ValueError("Le client Supabase n'est pas initialisé (vérifiez SUPABASE_URL et SUPABASE_KEY).")

        response = (
            supabase
            .storage
            .from_("Exile_images")
            .upload(
                final_filename,
                file_content,
                {
                    "content-type": content_type,
                    "cache-control": "31536000, immutable",
                    "upsert": "false",
                },
            )
        )

        print(
            f"Fichier uploadé avec succès: {final_filename}"
        )

        return {
            "response": response,
            "filename": final_filename,
        }

    except Exception as e:
        print(
            f"Erreur upload fichier Supabase: {e}"
        )
        raise


# ============================================================
# URL SIGNÉE VIDÉO
# ============================================================

def get_signed_url(filename, expire=3600):
    """
    Génère une URL signée temporaire pour une vidéo.
    """

    if not supabase:
        return None

    try:
        response = (
            supabase
            .storage
            .from_("Exile_videos")
            .create_signed_url(
                filename,
                expire,
            )
        )

        if isinstance(response, dict):
            return response.get("signed_url")

        return response
    except Exception as e:
        print(f"Erreur génération URL vidéo: {e}")
        return None

def get_public_url(bucket_name, filename):
    """
    Retourne l'URL publique directe d'un fichier stocké dans Supabase Storage.
    """
    try:
        res = supabase.storage.from_(bucket_name).get_public_url(filename)
        if isinstance(res, str):
            return res
        if isinstance(res, dict) and "publicUrl" in res:
            return res["publicUrl"]
        return f"{settings.SUPABASE_URL}/storage/v1/object/public/{bucket_name}/{filename}"
    except Exception:
        return f"{settings.SUPABASE_URL}/storage/v1/object/public/{bucket_name}/{filename}"


def upload_pub_media(file, is_video=False):
    """
    Upload un média publicitaire (image, GIF ou vidéo) dans le bon bucket Supabase et retourne son URL publique.
    """
    bucket_name = "Exile_videos" if is_video else "Exile_images"
    if is_video:
        res = upload_video(file)
    else:
        res = upload_file(file)
    filename = res.get("filename")
    return get_public_url(bucket_name, filename)

