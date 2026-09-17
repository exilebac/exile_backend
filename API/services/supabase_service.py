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
    Upload une vidéo dans le bucket Exile_videos ou dans le stockage local Django (media/videos).

    Le nom final est rendu unique afin d'éviter les doublons.
    """

    try:
        if hasattr(file, "read"):
            file_content = file.read()
            if hasattr(file, "seek"):
                file.seek(0)
        else:
            file_content = file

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
        # Upload Supabase si disponible
        # ----------------------------------------------------
        if supabase:
            try:
                print(f"Upload vidéo Supabase: {final_filename}")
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
                print(f"Vidéo uploadée sur Supabase avec succès: {final_filename}")
                return {
                    "response": response,
                    "filename": final_filename,
                }
            except Exception as se:
                print(f"Avertissement upload vidéo Supabase ({se}), basculement en local.")

        # ----------------------------------------------------
        # Fallback local Django media
        # ----------------------------------------------------
        videos_dir = os.path.join(settings.MEDIA_ROOT, "videos")
        os.makedirs(videos_dir, exist_ok=True)
        local_path = os.path.join(videos_dir, final_filename)
        with open(local_path, "wb") as f:
            f.write(file_content)

        print(f"Vidéo sauvegardée en local: {local_path}")
        return {
            "response": None,
            "filename": final_filename,
            "local_path": f"/media/videos/{final_filename}",
        }

    except Exception as e:
        print(
            f"Erreur upload vidéo: {e}"
        )
        raise


# ============================================================
# UPLOAD IMAGE / FICHIER
# ============================================================

def upload_file(file, filename=None):
    """
    Upload une image dans Exile_images ou dans le stockage local Django (media/images).
    """

    try:
        if hasattr(file, "read"):
            file_content = file.read()
            if hasattr(file, "seek"):
                file.seek(0)
        else:
            file_content = file

        if not file_content:
            raise ValueError("Le fichier est vide.")

        if filename:
            original_name = os.path.basename(filename)
        else:
            original_name = os.path.basename(
                getattr(file, "name", "image")
            )

        name, extension = os.path.splitext(original_name)
        if not extension:
            extension = ".jpg"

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
            content_type = "image/jpeg"

        # ----------------------------------------------------
        # Upload Supabase si disponible
        # ----------------------------------------------------
        if supabase:
            try:
                print(f"Upload image Supabase: {final_filename}")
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
                print(f"Fichier uploadé sur Supabase avec succès: {final_filename}")
                return {
                    "response": response,
                    "filename": final_filename,
                }
            except Exception as se:
                print(f"Avertissement upload image Supabase ({se}), basculement en local.")

        # ----------------------------------------------------
        # Fallback local Django media
        # ----------------------------------------------------
        images_dir = os.path.join(settings.MEDIA_ROOT, "images")
        os.makedirs(images_dir, exist_ok=True)
        local_path = os.path.join(images_dir, final_filename)
        with open(local_path, "wb") as f:
            f.write(file_content)

        print(f"Fichier image sauvegardé en local: {local_path}")
        return {
            "response": None,
            "filename": final_filename,
            "local_path": f"/media/images/{final_filename}",
        }

    except Exception as e:
        print(
            f"Erreur upload fichier: {e}"
        )
        raise


# ============================================================
# URL SIGNÉE VIDÉO
# ============================================================

def get_signed_url(filename, expire=3600):
    """
    Génère une URL pour une vidéo (Supabase ou média local).
    """
    if not filename:
        return None

    clean = str(filename).strip()
    if clean.startswith("http://") or clean.startswith("https://"):
        return clean
    if clean.startswith("/media/"):
        return clean

    clean_name = clean.lstrip("/")

    if supabase:
        try:
            response = (
                supabase
                .storage
                .from_("Exile_videos")
                .create_signed_url(
                    clean_name,
                    expire,
                )
            )

            if isinstance(response, dict):
                return response.get("signed_url")

            if response:
                return response
        except Exception as e:
            print(f"Erreur génération URL signée Supabase: {e}")

    return f"/media/videos/{clean_name}"

def get_public_url(bucket_name, filename):
    """
    Retourne l'URL publique directe d'un fichier stocké (Supabase ou média local).
    """
    if not filename:
        return None

    clean = str(filename).strip()
    if clean.startswith("http://") or clean.startswith("https://"):
        return clean
    if clean.startswith("/media/"):
        return clean

    clean_name = clean.lstrip("/")

    if supabase:
        try:
            res = supabase.storage.from_(bucket_name).get_public_url(clean_name)
            if isinstance(res, str):
                return res
            if isinstance(res, dict) and "publicUrl" in res:
                return res["publicUrl"]
            if getattr(settings, "SUPABASE_URL", ""):
                return f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/public/{bucket_name}/{clean_name}"
        except Exception:
            pass

    subdir = "videos" if "video" in bucket_name.lower() else "images"
    return f"/media/{subdir}/{clean_name}"


def upload_pub_media(file, is_video=False):
    """
    Upload un média publicitaire (image, GIF ou vidéo) et retourne son URL publique.
    """
    bucket_name = "Exile_videos" if is_video else "Exile_images"
    if is_video:
        res = upload_video(file)
    else:
        res = upload_file(file)
    filename = res.get("filename")
    return get_public_url(bucket_name, filename)

