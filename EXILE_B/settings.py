
import os
import environ
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# ============================================================
# ENVIRONMENT
# ============================================================

env = environ.Env(
    DEBUG=(bool, False)
)

# Local : lecture du fichier .env
# Render : utilise directement les variables d'environnement
environ.Env.read_env(str(BASE_DIR / ".env"))


# ============================================================
# CORE SETTINGS
# ============================================================

SECRET_KEY = env(
    "SECRET_KEY",
    default="django-insecure-k9x@^b3!+18r#&m4_2(v90$k!z7890w#q1x&l=5m*p4o-8"
)

DEBUG = env("DEBUG")

ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "exile-backend-9q6o.onrender.com"]
)


# ============================================================
# SUPABASE
# ============================================================

SUPABASE_URL = env("SUPABASE_URL", default="")

SUPABASE_KEY = env("SUPABASE_KEY", default="")


# ============================================================
# DATABASE
# ============================================================
#
# DATABASE_URL doit maintenant pointer vers
# Supabase PostgreSQL.
#
# Exemple :
#
# DATABASE_URL=postgresql://postgres.xxxxx:mot_de_passe@....pooler.supabase.com:5432/postgres
#
# Django utilise automatiquement PostgreSQL si DATABASE_URL
# est présente. Sinon, utilise SQLite pour le développement local.
#

if "DATABASE_URL" in env:
    DATABASES = {
        "default": env.db("DATABASE_URL")
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# ============================================================
# CORS
# ============================================================

CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:5173",
    "https://exile-backend-9q6o.onrender.com",
    "https://exoe.netlify.app",
    "https://exoe.vercel.app",
    "https://exoe-neat4e0ph-exile-team1.vercel.app",
    "https://exoe-grznqf1hw-exile-team1.vercel.app",
    "https://exoe-9vi19nbq0-exile-team1.vercel.app",
]

CORS_ALLOW_CREDENTIALS = True


# ============================================================
# AUTHENTICATION
# ============================================================

AUTH_USER_MODEL = "users.CustomUser"


# ============================================================
# INSTALLED APPS
# ============================================================

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "rest_framework",
    "channels",

    "users",
    "API",
    "accueil",
    "demande",
    "evenement",
    "abonnement",
    "profil",
    "activities",
    "badges",
    "conversations",
    "blocked",
    "videos",

    "drf_spectacular",
    "drf_spectacular_sidecar",

    "corsheaders",
]

# ============================================================
# CHANNELS / WEBSOCKET
# ============================================================

ASGI_APPLICATION = "EXILE_B.asgi.application"

REDIS_URL = env("REDIS_URL", default=None)

if REDIS_URL:
    try:
        import channels_redis
        CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels_redis.core.RedisChannelLayer",
                "CONFIG": {
                    "hosts": [REDIS_URL],
                },
            },
        }
    except ImportError:
        CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer",
            }
        }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }


# ============================================================
# MIDDLEWARE
# ============================================================

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",

    "django.middleware.security.SecurityMiddleware",

    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",

    "django.middleware.common.CommonMiddleware",

    "django.middleware.csrf.CsrfViewMiddleware",

    "django.contrib.auth.middleware.AuthenticationMiddleware",

    "django.contrib.messages.middleware.MessageMiddleware",

    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ============================================================
# DJANGO REST FRAMEWORK
# ============================================================

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),

    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),

    "DEFAULT_SCHEMA_CLASS":
        "drf_spectacular.openapi.AutoSchema",
}


# ============================================================
# SIMPLE JWT CONFIGURATION
# ============================================================

from datetime import timedelta

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=7),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=60),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "UPDATE_LAST_LOGIN": False,

    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "VERIFYING_KEY": None,
    "AUDIENCE": None,
    "ISSUER": None,

    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "USER_AUTHENTICATION_RULE": lambda user: user is not None and user.is_active,

    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
    "TOKEN_TYPE_CLAIM": "token_type",
}


# ============================================================
# CACHE CONFIGURATION
# ============================================================

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}


# ============================================================
# TEMPLATES
# ============================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",

        "DIRS": [
            BASE_DIR / "templates"
        ],

        "APP_DIRS": True,

        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",

                "django.template.context_processors.request",

                "django.contrib.auth.context_processors.auth",

                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ============================================================
# STATIC & MEDIA
# ============================================================

MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"


STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_STORAGE = (
    "whitenoise.storage.CompressedManifestStaticFilesStorage"
)


# ============================================================
# URL / WSGI
# ============================================================

ROOT_URLCONF = "EXILE_B.urls"

WSGI_APPLICATION = "EXILE_B.wsgi.application"


# ============================================================
# PASSWORD VALIDATION
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME":
            "django.contrib.auth.password_validation.MinimumLengthValidator",

        "OPTIONS": {
            "min_length": 8
        },
    },
]


# ============================================================
# INTERNATIONALIZATION
# ============================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# ============================================================
# DEFAULT PRIMARY KEY
# ============================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

import os
import environ
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# ============================================================
# ENVIRONMENT
# ============================================================

env = environ.Env(
    DEBUG=(bool, False)
)

# Local : lecture du fichier .env
# Render : utilise directement les variables d'environnement
environ.Env.read_env(str(BASE_DIR / ".env"))


# ============================================================
# CORE SETTINGS
# ============================================================

SECRET_KEY = env("SECRET_KEY")

DEBUG = env("DEBUG")

ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=["*", "localhost", "127.0.0.1", ".trycloudflare.com", "exile-backend-9q6o.onrender.com"]
)

# Taille maximale d'envoi pour les fichiers multimédias publicitaires (GIF, Vidéos, etc.) : 50 Mo
DATA_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024


# ============================================================
# SUPABASE
# ============================================================

SUPABASE_URL = env("SUPABASE_URL", default="")

SUPABASE_KEY = env("SUPABASE_KEY", default="")


# ============================================================
# DATABASE
# ============================================================
#
# DATABASE_URL doit maintenant pointer vers
# Supabase PostgreSQL.
#
# Exemple :
#
# DATABASE_URL=postgresql://postgres.xxxxx:mot_de_passe@....pooler.supabase.com:5432/postgres
#
# Django utilise automatiquement PostgreSQL si DATABASE_URL
# est présente. Sinon, utilise SQLite pour le développement local.
#

if "DATABASE_URL" in env:
    DATABASES = {
        "default": env.db("DATABASE_URL")
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# ============================================================
# CORS
# ============================================================

CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:5173",
    "https://exile-backend-9q6o.onrender.com",
    "https://exoe.netlify.app",
    "https://exoe.vercel.app",
    "https://exoe-neat4e0ph-exile-team1.vercel.app",
    "https://exoe-grznqf1hw-exile-team1.vercel.app",
    "https://exoe-9vi19nbq0-exile-team1.vercel.app",
]

CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https://.*\.trycloudflare\.com$",
    r"^http://192\.168\.\d+\.\d+(:\d+)?$",
    r"^http://10\.\d+\.\d+\.\d+(:\d+)?$",
]

CORS_ALLOW_CREDENTIALS = True

from corsheaders.defaults import default_headers

CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-vault-request",
    "x-vault-token",
    "x-device-name",
]


# ============================================================
# AUTHENTICATION
# ============================================================

AUTH_USER_MODEL = "users.CustomUser"


# ============================================================
# INSTALLED APPS
# ============================================================

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "channels",

    "users",
    "API",
    "accueil",
    "demande",
    "evenement",
    "abonnement",
    "profil",
    "activities",
    "badges",
    "conversations",
    "blocked",
    "videos",

    "drf_spectacular",
    "drf_spectacular_sidecar",

    "corsheaders",
]

# ============================================================
# CHANNELS / WEBSOCKET
# ============================================================

ASGI_APPLICATION = "EXILE_B.asgi.application"

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}


# ============================================================
# MIDDLEWARE
# ============================================================

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",

    "django.middleware.security.SecurityMiddleware",

    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",

    "django.middleware.common.CommonMiddleware",

    "django.middleware.csrf.CsrfViewMiddleware",

    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "API.middleware.UserActivityMiddleware",

    "django.contrib.messages.middleware.MessageMiddleware",

    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ============================================================
# DJANGO REST FRAMEWORK
# ============================================================

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),

    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),

    "DEFAULT_THROTTLE_RATES": {
        'sensitive_actions': '5/minute',  # 5 essais max par minute
        'login': '10/minute',             # 10 essais max par minute
    },

    "DEFAULT_SCHEMA_CLASS":
        "drf_spectacular.openapi.AutoSchema",
}


# ============================================================
# SIMPLE JWT CONFIGURATION
# ============================================================

from datetime import timedelta

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=7),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=60),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "UPDATE_LAST_LOGIN": False,

    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "VERIFYING_KEY": None,
    "AUDIENCE": None,
    "ISSUER": None,

    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "USER_AUTHENTICATION_RULE": lambda user: user is not None and user.is_active,

    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
    "TOKEN_TYPE_CLAIM": "token_type",
}


# ============================================================
# CACHE CONFIGURATION
# ============================================================

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}


# ============================================================
# TEMPLATES
# ============================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",

        "DIRS": [
            BASE_DIR / "templates"
        ],

        "APP_DIRS": True,

        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",

                "django.template.context_processors.request",

                "django.contrib.auth.context_processors.auth",

                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ============================================================
# STATIC & MEDIA
# ============================================================

MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"


STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_STORAGE = (
    "whitenoise.storage.CompressedManifestStaticFilesStorage"
)


# ============================================================
# URL / WSGI
# ============================================================

ROOT_URLCONF = "EXILE_B.urls"

WSGI_APPLICATION = "EXILE_B.wsgi.application"


# ============================================================
# PASSWORD VALIDATION
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME":
            "django.contrib.auth.password_validation.MinimumLengthValidator",

        "OPTIONS": {
            "min_length": 8
        },
    },
]


# ============================================================
# INTERNATIONALIZATION
# ============================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# ============================================================
# DEFAULT PRIMARY KEY
# ============================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ============================================================
# EMAIL / RESEND CONFIGURATION
# ============================================================

RESEND_API_KEY = os.getenv("RESEND_API_KEY", "re_LffRShMQ_3RSMcAvwbXSaCGiDSoxW3r6Q")
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.resend.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "resend"
EMAIL_HOST_PASSWORD = RESEND_API_KEY
DEFAULT_FROM_EMAIL = "Exile Platform <onboarding@resend.dev>"

# ============================================================
# PASSERELLE DE PAIEMENT PGECOM (MONCASH, NATCASH, CARTES)
# ============================================================
PGECOM_PUBLIC_KEY = os.getenv("PGECOM_PUBLIC_KEY") or os.getenv("PgCom_Public_Key", "pk_b8a2e3e767e4d9f6")
PGECOM_SECRET_KEY = os.getenv("PGECOM_SECRET_KEY") or os.getenv("PgCom_Secret Key") or os.getenv("PgCom_Secret_Key", "sk_f267d790290218fe164562e11e3120a8")
PGECOM_MERCHANT_ID = os.getenv("PGECOM_MERCHANT_ID") or "8ccddab1-3175-405f-9878-ee5fae1562a8"
PGECOM_BASE_URL = os.getenv("PGECOM_BASE_URL") or "https://sandbox.pgecom.com/api"
FRONTEND_URL = os.getenv("FRONTEND_URL", "https://exoe.vercel.app")
BACKEND_WEBHOOK_URL = os.getenv("BACKEND_WEBHOOK_URL", "https://exile-backend.onrender.com")

