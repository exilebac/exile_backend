import time
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.authentication import JWTAuthentication

User = get_user_model()
_LAST_SEEN_THROTTLE = {}

class UserActivityMiddleware:
    """
    Middleware qui detecte automatiquement les utilisateurs actifs (via Session, JWT ou identifiant)
    et met a jour last_login_time et last_login_ip en base de donnees.
    Throttle a 1 mise a jour maximum par minute par utilisateur pour preserver les performances.
    """
    def __init__(self, get_response):
        self.get_response = get_response
        self.jwt_authenticator = JWTAuthentication()

    def __call__(self, request):
        response = self.get_response(request)
        try:
            user = None
            if hasattr(request, 'user') and request.user and request.user.is_authenticated:
                user = request.user
            else:
                auth_header = request.META.get('HTTP_AUTHORIZATION')
                if auth_header and auth_header.startswith('Bearer '):
                    try:
                        raw_token = auth_header.split(' ', 1)[1].strip()
                        validated_token = self.jwt_authenticator.get_validated_token(raw_token)
                        user = self.jwt_authenticator.get_user(validated_token)
                    except Exception:
                        pass

                if not user:
                    user_uuid = request.GET.get('user_uuid') or request.GET.get('user_id')
                    if user_uuid:
                        try:
                            clean_uuid = str(user_uuid).strip()
                            if clean_uuid.isdigit():
                                user = User.objects.filter(id=int(clean_uuid)).first()
                            else:
                                user = User.objects.filter(username=clean_uuid).first()
                        except Exception:
                            pass

            if user and hasattr(user, 'id'):
                now_ts = time.time()
                last_seen = _LAST_SEEN_THROTTLE.get(user.id, 0)
                if now_ts - last_seen > 60:
                    _LAST_SEEN_THROTTLE[user.id] = now_ts
                    
                    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
                    if x_forwarded_for:
                        client_ip = x_forwarded_for.split(',')[-1].strip()
                    else:
                        client_ip = request.META.get('REMOTE_ADDR') or '127.0.0.1'

                    User.objects.filter(id=user.id).update(
                        last_login_time=timezone.now(),
                        last_login_ip=client_ip
                    )

                    # Mettre à jour la session active de l'utilisateur
                    from users.models import UserSession
                    UserSession.objects.filter(
                        user_id=user.id,
                        is_revoked=False,
                        ip_address=client_ip
                    ).order_by('-last_activity')[:1].update(last_activity=timezone.now())
        except Exception:
            pass

        return response
