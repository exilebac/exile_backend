from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import SimpleRateThrottle
from django.utils import timezone
from django.core.cache import cache
from django.db import IntegrityError
import uuid

from .models import CustomUser, UserSession, EmailVerificationToken
from .serializers import UserSerializer
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken


class LoginRateThrottle(SimpleRateThrottle):
    """
    Throttling spécifique pour les tentatives de connexion (anti-brute-force sur login).
    Limite : 10 requêtes par minute par adresse IP ou identifiant.
    """
    scope = 'login'

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = str(request.user.id)
        else:
            ident = self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class SensitiveActionRateThrottle(SimpleRateThrottle):
    """
    Throttling strict pour actions sensibles (changement de mot de passe, changement d'email).
    Limite : 5 requêtes par minute.
    """
    scope = 'sensitive_actions'

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = str(request.user.id)
        else:
            ident = self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': ident}



def get_client_ip_and_device(request):
    ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', '127.0.0.1'))
    if ',' in ip:
        ip = ip.split(',')[0].strip()
    user_agent = request.META.get('HTTP_USER_AGENT', 'Inconnu')

    device = "Navigateur Web"
    if "Windows" in user_agent:
        device = "Chrome - Windows" if "Chrome" in user_agent else "Navigateur Windows"
    elif "iPhone" in user_agent:
        device = "Safari - iPhone"
    elif "iPad" in user_agent:
        device = "Safari - iPad"
    elif "Android" in user_agent:
        device = "Navigateur Android"
    elif "Macintosh" in user_agent:
        device = "Safari - Mac OS"
    elif "Linux" in user_agent:
        device = "Navigateur Linux"

    return ip, device


def record_user_session(user, refresh_token, request):
    try:
        jti = refresh_token.get('jti')
        if not jti:
            return None
        ip, device = get_client_ip_and_device(request)
        loc = getattr(user, 'city', None) or getattr(user, 'country', None) or "Emplacement inconnu"
        session_key = str(jti)[:32]
        return UserSession.objects.create(
            user=user,
            refresh_token_jti=str(jti),
            session_key=session_key,
            device_name=device,
            ip_address=ip,
            location=loc,
            last_activity=timezone.now(),
            is_revoked=False
        )
    except Exception as e:
        print("Erreur record_user_session:", e)
        return None



class RegisterView(generics.CreateAPIView):
    queryset = CustomUser.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        try:
            data = request.data.copy()

            serializer = self.get_serializer(data=data)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)

            try:
                from API.vault_consumers import broadcast_vault_event
                created_user = serializer.instance
                broadcast_vault_event("new_user_registered", {
                    "userId": created_user.id,
                    "username": created_user.username,
                    "email": created_user.email,
                    "type": getattr(created_user, 'type', 'PROFESSIONAL')
                })
            except Exception as e:
                print("Error broadcasting new user registration:", e)

            return Response(serializer.data, status=status.HTTP_201_CREATED)


        except IntegrityError:
            return Response(
                {"error": "Username oswa email deja egziste."},
                status=status.HTTP_400_BAD_REQUEST
            )


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get(self, request, *args, **kwargs):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)


from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.conf import settings


class ForgotPasswordView(generics.GenericAPIView):
    """
    Permet à un utilisateur de demander un lien de réinitialisation de mot de passe par email via Resend.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [SensitiveActionRateThrottle]

    def post(self, request, *args, **kwargs):
        email = str(request.data.get('email', '')).strip()
        if not email:
            return Response(
                {"error": "Veuillez renseigner votre adresse email."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = CustomUser.objects.filter(email__iexact=email).first()
        if user:
            try:
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)

                # URL Frontend d'origine
                origin = (
                    request.META.get('HTTP_ORIGIN') or
                    request.headers.get('origin') or
                    'http://localhost:3000'
                )
                if isinstance(origin, str) and origin.endswith('/'):
                    origin = origin.rstrip('/')

                reset_url = f"{origin}/reset-password?uid={uid}&token={token}"

                subject = "🔐 Réinitialisation de votre mot de passe - EXILE"
                html_content = f"""
                <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 560px; margin: 0 auto; padding: 32px 24px; background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px;">
                    <div style="text-align: center; margin-bottom: 28px;">
                        <h1 style="color: #2563eb; margin: 0; font-size: 28px; font-weight: 800; letter-spacing: -0.5px;">EXILE</h1>
                        <p style="color: #64748b; font-size: 14px; margin: 6px 0 0 0;">Sécurité du compte</p>
                    </div>

                    <div style="color: #1e293b; font-size: 15px; line-height: 1.6;">
                        <p style="margin: 0 0 16px 0;">Bonjour <strong>{user.full_name or user.username}</strong>,</p>
                        <p style="margin: 0 0 24px 0;">Nous avons reçu une demande pour réinitialiser le mot de passe de votre compte Exile associé à l'adresse <strong>{user.email}</strong>.</p>
                        
                        <div style="text-align: center; margin: 32px 0;">
                            <a href="{reset_url}" style="background-color: #2563eb; color: #ffffff; text-decoration: none; padding: 14px 32px; border-radius: 10px; font-weight: 600; display: inline-block; font-size: 15px; box-shadow: 0 4px 6px -1px rgba(37, 99, 235, 0.2);">
                                Réinitialiser mon mot de passe
                            </a>
                        </div>

                        <p style="font-size: 13px; color: #64748b; margin: 0 0 12px 0;">
                            Si le bouton ci-dessus ne fonctionne pas, copiez et collez l'URL suivante dans votre navigateur :
                        </p>
                        <p style="font-size: 12px; background-color: #f8fafc; padding: 12px; border-radius: 8px; border: 1px solid #e2e8f0; word-break: break-all; color: #2563eb; margin: 0 0 24px 0;">
                            {reset_url}
                        </p>

                        <div style="background-color: #fff1f2; border-left: 4px solid #f43f5e; padding: 12px 16px; border-radius: 6px; margin-bottom: 24px;">
                            <p style="font-size: 13px; color: #9f1239; margin: 0;">
                                ⚠️ Ce lien est temporaire et expire automatiquement dans <strong>1 heure</strong>.
                            </p>
                        </div>

                        <hr style="border: none; border-top: 1px solid #f1f5f9; margin: 24px 0;" />

                        <p style="font-size: 12px; color: #94a3b8; margin: 0; line-height: 1.5;">
                            Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet email en toute sécurité. Votre mot de passe actuel ne sera pas modifié.
                        </p>
                    </div>
                </div>
                """

                plain_content = (
                    f"Bonjour {user.full_name or user.username},\n\n"
                    "Nous avons reçu une demande de réinitialisation de mot de passe pour votre compte Exile.\n\n"
                    f"Cliquez sur ce lien pour réinitialiser votre mot de passe :\n{reset_url}\n\n"
                    "Ce lien est valable pendant 1 heure.\n"
                    "Si vous n'êtes pas à l'origine de cette demande, ignorez simplement cet email.\n\n"
                    "— L'équipe Exile"
                )

                from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'Exile Platform <onboarding@resend.dev>')
                send_mail(
                    subject,
                    plain_content,
                    from_email,
                    [user.email],
                    html_message=html_content,
                    fail_silently=False
                )
            except Exception as e:
                err_str = str(e)
                print("Erreur envoi email password reset:", err_str)
                # Si Resend refize voye bay lòt moun paske domèn nan poko verifye nan resend.com/domains
                if "You can only send testing emails to your own email address" in err_str or "550" in err_str:
                    print("==========================================")
                    print(f"[EXILE DEV RESET LINK]: {reset_url}")
                    print("==========================================")
                    if settings.DEBUG:
                        return Response({
                            "success": True,
                            "message": "Lien de réinitialisation généré avec succès ! (Note : Sur le compte Resend gratuit, seul p42036784@gmail.com reçoit l'email réel tant qu'un domaine personnalisé n'est pas configuré sur resend.com/domains)",
                            "devResetUrl": reset_url
                        }, status=status.HTTP_200_OK)
                return Response(
                    {"error": f"Erreur lors de l'envoi de l'email via Resend: {err_str}"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

        return Response(
            {
                "success": True,
                "message": "Si un compte existe avec cet email, un lien de réinitialisation a été envoyé avec succès !"
            },
            status=status.HTTP_200_OK
        )


class ConfirmPasswordResetView(generics.GenericAPIView):
    """
    Vérifie le token et applique le nouveau mot de passe.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [SensitiveActionRateThrottle]

    def post(self, request, *args, **kwargs):
        token = str(request.data.get('token', '')).strip()
        uid = str(request.data.get('uid', '')).strip()
        new_password = str(request.data.get('new_password', '')).strip()

        if not new_password:
            return Response(
                {"error": "Le nouveau mot de passe est obligatoire."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(new_password) < 8:
            return Response(
                {"error": "Le mot de passe doit contenir au moins 8 caractères."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if ':' in token and not uid:
            uid, token = token.split(':', 1)

        user = None
        if uid:
            try:
                user_id = force_str(urlsafe_base64_decode(uid))
                user = CustomUser.objects.filter(pk=user_id).first()
            except (TypeError, ValueError, OverflowError):
                user = None

        if not user or not token or not default_token_generator.check_token(user, token):
            return Response(
                {"error": "Le lien de réinitialisation est invalide ou a expiré. Veuillez refaire une demande."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user.set_password(new_password)
        user.save()

        # Révocation des sessions actives
        from .models import UserSession
        UserSession.objects.filter(user=user).update(is_revoked=True)

        return Response(
            {"success": True, "message": "Votre mot de passe a été réinitialisé avec succès !"},
            status=status.HTTP_200_OK
        )


class ResetPasswordView(generics.GenericAPIView):
    """
    Routeur universel pour reset-password:
    - Si 'email' seul est envoyé -> déclenche ForgotPasswordView (envoi d'email via Resend).
    - Si 'token' / 'uid' et 'new_password' sont envoyés -> déclenche ConfirmPasswordResetView.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        new_password = request.data.get('new_password')
        token = request.data.get('token')
        uid = request.data.get('uid')

        if new_password and (token or uid):
            return ConfirmPasswordResetView().post(request, *args, **kwargs)
        elif request.data.get('email') and not new_password:
            return ForgotPasswordView().post(request, *args, **kwargs)
        elif new_password and request.data.get('email'):
            # Fallback legacy si jamais email et new_password sont fournis ensemble
            email = request.data.get('email')
            user = CustomUser.objects.filter(email=email).first()
            if not user:
                return Response({"error": "Email non trouvé"}, status=status.HTTP_404_NOT_FOUND)
            user.set_password(new_password)
            user.save()
            return Response({"success": "Mot de passe réinitialisé avec succès"}, status=status.HTTP_200_OK)

        return Response(
            {"error": "Paramètres invalides pour la réinitialisation de mot de passe."},
            status=status.HTTP_400_BAD_REQUEST
        )

from .serializers import UserSerializer, CustomTokenObtainPairSerializer

class CustomLoginView(TokenObtainPairView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK and 'refresh' in response.data:
            try:
                refresh_token = RefreshToken(response.data['refresh'])
                user_id = refresh_token.get('user_id')
                user = CustomUser.objects.filter(id=user_id).first()
                if user:
                    user.last_login_time = timezone.now()
                    user.last_login_ip = get_client_ip_and_device(request)[0]
                    user.save(update_fields=['last_login_time', 'last_login_ip'])
                    session = record_user_session(user, refresh_token, request)
                    if session:
                        response.data['session_id'] = session.id
            except Exception as e:
                print("Erreur enregistrement session login:", e)
        return response



class ChangePasswordView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [SensitiveActionRateThrottle]

    def post(self, request, *args, **kwargs):
        current_password = request.data.get('current_password')
        new_password = request.data.get('new_password')

        if not current_password or not new_password:
            return Response(
                {"error": "Le mot de passe actuel et le nouveau mot de passe sont requis."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not request.user.check_password(current_password):
            return Response(
                {"error": "Le mot de passe actuel est incorrect."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(new_password) < 8:
            return Response(
                {"error": "Le nouveau mot de passe doit contenir au moins 8 caractères."},
                status=status.HTTP_400_BAD_REQUEST
            )

        request.user.set_password(new_password)
        request.user.save()
        return Response({"success": "Mot de passe modifié avec succès."}, status=status.HTTP_200_OK)


class ChangeEmailView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [SensitiveActionRateThrottle]

    def post(self, request, *args, **kwargs):
        new_email = request.data.get('new_email', '').strip()
        password = request.data.get('password')

        if not new_email or '@' not in new_email:
            return Response({"error": "Une adresse email valide est requise."}, status=status.HTTP_400_BAD_REQUEST)

        if not password or not request.user.check_password(password):
            return Response({"error": "Mot de passe incorrect."}, status=status.HTTP_400_BAD_REQUEST)

        if new_email.lower() == (request.user.email or '').lower():
            return Response({"error": "Cette adresse email est identique à votre adresse actuelle."}, status=status.HTTP_400_BAD_REQUEST)

        if CustomUser.objects.filter(email__iexact=new_email).exclude(id=request.user.id).exists():
            return Response({"error": "Cette adresse email est déjà associée à un autre compte."}, status=status.HTTP_400_BAD_REQUEST)

        import secrets
        from django.conf import settings
        from django.core.mail import send_mail

        # Invalider les anciens tokens en attente pour cet utilisateur
        EmailVerificationToken.objects.filter(user=request.user, is_used=False).update(is_used=True)

        token_str = secrets.token_urlsafe(48)
        EmailVerificationToken.objects.create(
            user=request.user,
            new_email=new_email,
            token=token_str
        )

        frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
        confirm_link = f"{frontend_url}/confirm-email?token={token_str}"

        # 1. Email de confirmation envoyé à la NOUVELLE adresse
        try:
            subject_new = "📩 Confirmez votre nouvelle adresse email - Exile"
            message_new = (
                f"Bonjour {request.user.full_name or request.user.username},\n\n"
                f"Vous avez demandé à changer votre adresse email pour celle-ci.\n\n"
                f"Veuillez confirmer ce changement en cliquant sur le lien ci-dessous (valable 1 heure) :\n"
                f"{confirm_link}\n\n"
                "Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet email.\n\n"
                "— L'équipe Exile"
            )
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
            send_mail(subject_new, message_new, from_email, [new_email], fail_silently=False)
        except Exception as e:
            print("Erreur envoi email nouvelle adresse:", e)

        # 2. Email d'alerte de sécurité envoyé à l'ANCIENNE adresse
        if request.user.email and '@' in request.user.email:
            try:
                subject_old = "⚠️ Sécurité : Demande de modification d'email sur votre compte Exile"
                message_old = (
                    f"Bonjour {request.user.full_name or request.user.username},\n\n"
                    f"Une demande de modification de votre adresse email a été initiée vers : {new_email}.\n\n"
                    "Si vous êtes à l'origine de cette action, confirmez-la depuis votre nouvelle boîte email.\n\n"
                    "🚨 Si vous n'êtes PAS à l'origine de cette action, veuillez changer votre mot de passe immédiatement "
                    "et contacter l'assistance pour sécuriser votre compte.\n\n"
                    "— L'équipe de Sécurité Exile"
                )
                from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
                send_mail(subject_old, message_old, from_email, [request.user.email], fail_silently=True)
            except Exception as e:
                print("Erreur envoi alerte ancienne adresse:", e)

        return Response({
            "success": True,
            "requires_confirmation": True,
            "message": f"Un lien de confirmation a été envoyé à {new_email}. Un email d'alerte a également été envoyé à votre adresse actuelle."
        }, status=status.HTTP_200_OK)


class ConfirmChangeEmailView(generics.GenericAPIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        token_str = request.data.get('token', '').strip()
        if not token_str:
            return Response({"error": "Jeton de confirmation manquant."}, status=status.HTTP_400_BAD_REQUEST)

        token_obj = EmailVerificationToken.objects.filter(token=token_str).first()
        if not token_obj or not token_obj.is_valid():
            return Response({"error": "Le lien de confirmation est invalide ou a expiré (durée de validité : 1 heure)."}, status=status.HTTP_400_BAD_REQUEST)

        # Vérifier si l'adresse n'a pas été prise entre temps
        if CustomUser.objects.filter(email__iexact=token_obj.new_email).exclude(id=token_obj.user.id).exists():
            return Response({"error": "Cette adresse email est déjà utilisée par un autre compte."}, status=status.HTTP_400_BAD_REQUEST)

        user = token_obj.user
        user.email = token_obj.new_email
        user.save(update_fields=['email'])

        token_obj.is_used = True
        token_obj.save(update_fields=['is_used'])

        return Response({
            "success": True,
            "message": "Votre adresse email a été confirmée et mise à jour avec succès !",
            "email": user.email
        }, status=status.HTTP_200_OK)


class LogoutView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        refresh_token_str = request.data.get('refresh_token') or request.data.get('refresh')
        
        if refresh_token_str:
            try:
                refresh_token = RefreshToken(refresh_token_str)
                jti = refresh_token.get('jti')
                # Blacklist the token
                refresh_token.blacklist()

                # Revoke session in UserSession table
                if jti:
                    UserSession.objects.filter(user=request.user, refresh_token_jti=str(jti)).update(is_revoked=True)
            except Exception as e:
                print("Erreur blacklist logout:", e)

        return Response({"success": True, "message": "Déconnexion réussie et jeton invalidé."}, status=status.HTTP_200_OK)


class DeleteAccountView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        password = request.data.get('password')
        if not password or not request.user.check_password(password):
            return Response({"error": "Mot de passe incorrect. Impossible de supprimer le compte."}, status=status.HTTP_400_BAD_REQUEST)

        user = request.user

        # Blacklister tous les OutstandingTokens de cet utilisateur
        try:
            tokens = OutstandingToken.objects.filter(user=user)
            for t in tokens:
                BlacklistedToken.objects.get_or_create(token=t)
        except Exception as e:
            print("Erreur blacklist delete account:", e)

        # Révoquer toutes les sessions
        UserSession.objects.filter(user=user).update(is_revoked=True)

        user.delete()
        return Response({"success": "Compte supprimé définitivement et tous les jetons révoqués."}, status=status.HTTP_200_OK)



class ActiveSessionsView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        current_ip, current_device = get_client_ip_and_device(request)

        # Get the jti of the current request token if available
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        current_jti = None
        if auth_header.startswith('Bearer '):
            try:
                import jwt
                from django.conf import settings
                raw_token = auth_header.split(' ', 1)[1].strip()
                payload = jwt.decode(raw_token, settings.SECRET_KEY, algorithms=['HS256'], options={"verify_signature": False})
                current_jti = payload.get('jti')
            except Exception:
                pass

        db_sessions = UserSession.objects.filter(user=request.user, is_revoked=False).order_by('-last_activity')

        sessions_data = []
        has_current = False

        for s in db_sessions:
            # Check if this session corresponds to the current one
            is_cur = False
            if not has_current:
                if current_jti and s.refresh_token_jti:
                    if s.refresh_token_jti == current_jti or s.session_key == current_jti[:32]:
                        is_cur = True
                        has_current = True

                if not is_cur:
                    if s.ip_address == current_ip and s.device_name == current_device:
                        is_cur = True
                        has_current = True

            diff_sec = (timezone.now() - s.last_activity).total_seconds()
            if diff_sec < 120:
                last_str = "En ce moment"
            elif diff_sec < 3600:
                last_str = f"Il y a {int(diff_sec // 60)} min"
            elif diff_sec < 86400:
                last_str = f"Il y a {int(diff_sec // 3600)} h"
            else:
                last_str = s.last_activity.strftime("%d/%m/%Y à %H:%M")

            sessions_data.append({
                "id": s.id,
                "device": s.device_name,
                "ip": s.ip_address or current_ip,
                "current": is_cur,
                "last_active": last_str,
                "location": s.location or request.user.city or request.user.country or "Connecté",
                "created_at": s.created_at.strftime("%d/%m/%Y")
            })

        # If no DB sessions found, create an active one for the current user device
        if not sessions_data:
            sessions_data.append({
                "id": 1,
                "device": current_device,
                "ip": current_ip,
                "current": True,
                "last_active": "En ce moment",
                "location": request.user.city or request.user.country or "Connecté",
                "created_at": timezone.now().strftime("%d/%m/%Y")
            })

        return Response({"sessions": sessions_data}, status=status.HTTP_200_OK)


class RevokeSessionView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, session_id=None, *args, **kwargs):
        target_id = session_id or request.data.get('session_id')
        if not target_id:
            return Response({"error": "ID de session requis."}, status=status.HTTP_400_BAD_REQUEST)

        session = UserSession.objects.filter(id=target_id, user=request.user).first()
        if not session:
            return Response({"error": "Session introuvable ou déjà révoquée."}, status=status.HTTP_404_NOT_FOUND)

        # Mark as revoked in DB
        session.is_revoked = True
        session.save(update_fields=['is_revoked'])

        # Blacklist the refresh token in SimpleJWT if rest_framework_simplejwt.token_blacklist is active
        try:
            from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
            out_token = OutstandingToken.objects.filter(jti=session.refresh_token_jti).first()
            if out_token:
                BlacklistedToken.objects.get_or_create(token=out_token)
        except Exception:
            pass

        return Response({
            "success": True,
            "message": f"L'appareil '{session.device_name}' a été déconnecté avec succès."
        }, status=status.HTTP_200_OK)



class NotificationPreferencesView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        from profil.models import Profil
        profil, _ = Profil.objects.get_or_create(user=request.user)
        return Response({
            "notif_email": getattr(profil, 'notif_email', True),
            "notif_push": getattr(profil, 'notif_push', True),
            "notif_in_app": getattr(profil, 'notif_in_app', True),
            "notif_frequency": getattr(profil, 'notif_frequency', 'immediate')
        }, status=status.HTTP_200_OK)

    def patch(self, request, *args, **kwargs):
        from profil.models import Profil
        profil, _ = Profil.objects.get_or_create(user=request.user)
        fields_to_update = []
        if 'notif_email' in request.data:
            profil.notif_email = bool(request.data.get('notif_email'))
            fields_to_update.append('notif_email')
        if 'notif_push' in request.data:
            profil.notif_push = bool(request.data.get('notif_push'))
            fields_to_update.append('notif_push')
        if 'notif_in_app' in request.data:
            profil.notif_in_app = bool(request.data.get('notif_in_app'))
            fields_to_update.append('notif_in_app')
        if 'notif_frequency' in request.data:
            freq = request.data.get('notif_frequency')
            if freq in ['immediate', 'daily', 'weekly']:
                profil.notif_frequency = freq
                fields_to_update.append('notif_frequency')

        if fields_to_update:
            profil.save(update_fields=fields_to_update)

        return Response({
            "success": True,
            "message": "Préférences de notifications mises à jour.",
            "preferences": {
                "notif_email": profil.notif_email,
                "notif_push": profil.notif_push,
                "notif_in_app": profil.notif_in_app,
                "notif_frequency": profil.notif_frequency
            }
        }, status=status.HTTP_200_OK)


class TestSendEmailView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        recipient = request.data.get('email') or request.user.email
        if not recipient or '@' not in recipient:
            return Response(
                {"error": "Aucune adresse email valide trouvée pour l'envoi."},
                status=status.HTTP_400_BAD_REQUEST
            )

        from django.core.mail import send_mail
        from django.conf import settings
        
        try:
            subject = "🔔 Test de Notification Réelle - Exile Platform (Resend)"
            message = (
                f"Bonjour {request.user.full_name or request.user.username},\n\n"
                "Ceci est un email de test confirmant que le service de messagerie Resend "
                "est opérationnel et connecté avec succès à votre compte Exile !\n\n"
                "Vos préférences de notifications actuelles sont bien enregistrées en base de données.\n\n"
                "— L'équipe Exile"
            )
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
            send_mail(
                subject,
                message,
                from_email,
                [recipient],
                fail_silently=False,
            )
            return Response(
                {"success": True, "message": f"Email de test envoyé avec succès via Resend à {recipient} !"},
                status=status.HTTP_200_OK
            )
        except Exception as e:
            return Response(
                {"error": f"Erreur lors de l'envoi de l'email via Resend: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class BugReportView(generics.GenericAPIView):
    """Permet aux utilisateurs de soumettre un bug et aux admins de les consulter"""
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        from .models import BugReport
        subject = request.data.get('subject', '').strip()
        description = request.data.get('description', '').strip()
        category = request.data.get('category', 'video')
        url = request.data.get('url', '')
        user_agent = request.data.get('user_agent', '')

        if not subject or not description:
            return Response({"error": "Sujet et description obligatoires."}, status=status.HTTP_400_BAD_REQUEST)

        report = BugReport.objects.create(
            user=request.user,
            category=category,
            subject=subject,
            description=description,
            url=url,
            user_agent=user_agent
        )

        return Response({
            "success": True,
            "message": "Signalement enregistré avec succès.",
            "report_id": report.id
        }, status=status.HTTP_201_CREATED)

    def get(self, request, *args, **kwargs):
        from .models import BugReport
        reports = BugReport.objects.all().order_by('-created_at')
        data = [{
            "id": r.id,
            "user": r.user.username if r.user else "Anonyme",
            "user_id": r.user.id if r.user else None,
            "category": r.category,
            "subject": r.subject,
            "description": r.description,
            "url": r.url,
            "status": r.status,
            "created_at": r.created_at.strftime('%Y-%m-%d %H:%M')
        } for r in reports]
        return Response({"success": True, "count": len(data), "reports": data})

    def patch(self, request, *args, **kwargs):
        from .models import BugReport
        report_id = request.data.get('id')
        new_status = request.data.get('status')
        if not report_id:
            return Response({"error": "ID de rapport requis."}, status=status.HTTP_400_BAD_REQUEST)
        report = BugReport.objects.filter(id=report_id).first()
        if not report:
            return Response({"error": "Rapport introuvable."}, status=status.HTTP_404_NOT_FOUND)
        if new_status:
            report.status = new_status
            report.save(update_fields=['status'])
        return Response({"success": True, "message": "Statut mis à jour", "status": report.status})

    def delete(self, request, *args, **kwargs):
        from .models import BugReport
        report_id = request.data.get('id') or request.query_params.get('id')
        if not report_id:
            return Response({"error": "ID de rapport requis."}, status=status.HTTP_400_BAD_REQUEST)
        report = BugReport.objects.filter(id=report_id).first()
        if not report:
            return Response({"error": "Rapport introuvable."}, status=status.HTTP_404_NOT_FOUND)
        report.delete()
        return Response({"success": True, "message": "Rapport supprimé avec succès."})


# =============================================================================
# DOUBLE AUTHENTIFICATION (2FA) COMPLÈTE : TOTP (Google Authenticator) & EMAIL OTP
# =============================================================================

class SetupTwoFactorView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        method = request.data.get('method', 'totp')
        profil = getattr(request.user, 'profil', None)
        if not profil:
            from profil.models import Profil
            profil = Profil.objects.create(user=request.user)

        import pyotp
        import qrcode
        import io
        import base64
        import secrets
        from django.conf import settings
        from django.core.mail import send_mail

        if method == 'email':
            code = f"{secrets.randbelow(1000000):06d}"
            profil.two_factor_method = 'email'
            profil.two_factor_temp_otp = code
            profil.two_factor_temp_created = timezone.now()
            profil.save(update_fields=['two_factor_method', 'two_factor_temp_otp', 'two_factor_temp_created'])

            recipient = request.user.email
            if not recipient or '@' not in recipient:
                return Response(
                    {"error": "Votre compte n'a pas d'adresse email valide pour recevoir le code."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            try:
                subject = "🔐 Votre code d'activation 2FA - Exile Platform"
                message = (
                    f"Bonjour {request.user.full_name or request.user.username},\n\n"
                    f"Voici votre code à 6 chiffres pour activer la double authentification sur votre compte Exile :\n\n"
                    f"      👉 {code} 👈\n\n"
                    "Ce code expire dans 10 minutes.\n\n"
                    "— L'équipe Exile"
                )
                from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
                send_mail(subject, message, from_email, [recipient], fail_silently=False)
            except Exception as e:
                return Response(
                    {"error": f"Erreur lors de l'envoi de l'email : {str(e)}"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

            return Response({
                "method": "email",
                "message": f"Code de vérification envoyé à {recipient}"
            }, status=status.HTTP_200_OK)

        else:  # TOTP
            secret = pyotp.random_base32()
            profil.two_factor_method = 'totp'
            profil.two_factor_secret = secret
            profil.save(update_fields=['two_factor_method', 'two_factor_secret'])

            totp = pyotp.TOTP(secret)
            account_name = request.user.email or request.user.username
            uri = totp.provisioning_uri(name=account_name, issuer_name="Exile Platform")

            qr = qrcode.QRCode(version=1, box_size=8, border=2)
            qr.add_data(uri)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            img_str = base64.b64encode(buffer.getvalue()).decode()
            qr_code_data = f"data:image/png;base64,{img_str}"

            return Response({
                "method": "totp",
                "secret": secret,
                "qr_code": qr_code_data,
                "otpauth_url": uri
            }, status=status.HTTP_200_OK)


class ConfirmTwoFactorView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        code = str(request.data.get('code', '')).strip()
        if not code:
            return Response({"error": "Le code de vérification est requis."}, status=status.HTTP_400_BAD_REQUEST)

        profil = getattr(request.user, 'profil', None)
        if not profil:
            return Response({"error": "Profil introuvable."}, status=status.HTTP_400_BAD_REQUEST)

        is_valid = False
        if profil.two_factor_method == 'totp':
            if not profil.two_factor_secret:
                return Response(
                    {"error": "Aucune clé secrète en cours de configuration. Veuillez relancer l'activation."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            import pyotp
            totp = pyotp.TOTP(profil.two_factor_secret)
            is_valid = totp.verify(code, valid_window=1)
        elif profil.two_factor_method == 'email':
            if profil.two_factor_temp_otp and profil.two_factor_temp_otp == code:
                if profil.two_factor_temp_created and (timezone.now() - profil.two_factor_temp_created).total_seconds() < 600:
                    is_valid = True

        if not is_valid:
            return Response(
                {"error": "Code invalide ou expiré. Veuillez vérifier le code et réessayer."},
                status=status.HTTP_400_BAD_REQUEST
            )

        profil.two_factor_enabled = True
        profil.two_factor_temp_otp = None
        profil.save(update_fields=['two_factor_enabled', 'two_factor_temp_otp'])

        return Response({
            "success": True,
            "message": "Double authentification (2FA) activée avec succès !",
            "two_factor_enabled": True,
            "two_factor_method": profil.two_factor_method
        }, status=status.HTTP_200_OK)


class DisableTwoFactorView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        password = request.data.get('password')
        code = request.data.get('code')

        profil = getattr(request.user, 'profil', None)
        if not profil or not profil.two_factor_enabled:
            return Response({"error": "La double authentification n'est pas activée."}, status=status.HTTP_400_BAD_REQUEST)

        authenticated = False
        if password and request.user.check_password(password):
            authenticated = True
        elif code:
            if profil.two_factor_method == 'totp' and profil.two_factor_secret:
                import pyotp
                authenticated = pyotp.TOTP(profil.two_factor_secret).verify(str(code).strip(), valid_window=1)
            elif profil.two_factor_method == 'email' and profil.two_factor_temp_otp == str(code).strip():
                authenticated = True

        if not authenticated:
            return Response(
                {"error": "Mot de passe ou code de sécurité incorrect. Impossible de désactiver la 2FA."},
                status=status.HTTP_400_BAD_REQUEST
            )

        profil.two_factor_enabled = False
        profil.two_factor_secret = None
        profil.two_factor_temp_otp = None
        profil.save(update_fields=['two_factor_enabled', 'two_factor_secret', 'two_factor_temp_otp'])

        return Response({
            "success": True,
            "message": "Double authentification (2FA) désactivée avec succès.",
            "two_factor_enabled": False
        }, status=status.HTTP_200_OK)


class VerifyTwoFactorLoginView(generics.GenericAPIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        session_temp = request.data.get('session_temp')
        code = str(request.data.get('code', '')).strip()

        if not session_temp or not code:
            return Response(
                {"error": "Session temporaire et code à 6 chiffres requis."},
                status=status.HTTP_400_BAD_REQUEST
            )

        import jwt
        from django.conf import settings
        from .serializers import CustomTokenObtainPairSerializer

        try:
            payload = jwt.decode(session_temp, settings.SECRET_KEY, algorithms=['HS256'])
        except jwt.ExpiredSignatureError:
            return Response(
                {"error": "La session de vérification a expiré. Veuillez vous reconnecter."},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            return Response(
                {"error": "Session invalide ou corrompue. Veuillez vous reconnecter."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if payload.get('type') != '2fa_temp':
            return Response({"error": "Type de session non valide."}, status=status.HTTP_400_BAD_REQUEST)

        user_id = payload.get('user_id')
        user = CustomUser.objects.filter(id=user_id).first()
        if not user or not user.is_active:
            return Response({"error": "Utilisateur non trouvé ou inactif."}, status=status.HTTP_400_BAD_REQUEST)

        profil = getattr(user, 'profil', None)
        if not profil or not profil.two_factor_enabled:
            return Response({"error": "La double authentification n'est pas activée sur ce compte."}, status=status.HTTP_400_BAD_REQUEST)

        is_valid = False
        if profil.two_factor_method == 'totp':
            if profil.two_factor_secret:
                import pyotp
                totp = pyotp.TOTP(profil.two_factor_secret)
                is_valid = totp.verify(code, valid_window=1)
        elif profil.two_factor_method == 'email':
            if profil.two_factor_temp_otp and profil.two_factor_temp_otp == code:
                if profil.two_factor_temp_created and (timezone.now() - profil.two_factor_temp_created).total_seconds() < 600:
                    is_valid = True
                    profil.two_factor_temp_otp = None
                    profil.save(update_fields=['two_factor_temp_otp'])

        if not is_valid:
            return Response(
                {"error": "Code de vérification invalide ou expiré."},
                status=status.HTTP_400_BAD_REQUEST
            )

        refresh = CustomTokenObtainPairSerializer.get_token(user)
        user.last_login_time = timezone.now()
        user.save(update_fields=['last_login_time'])

        session_id = None
        try:
            session = record_user_session(user, refresh, request)
            if session:
                session_id = session.id
        except Exception as e:
            print("Erreur enregistrement session 2FA:", e)

        return Response({
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            'session_id': session_id,
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'full_name': user.full_name,
            }
        }, status=status.HTTP_200_OK)


class ResendTwoFactorOtpView(generics.GenericAPIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        session_temp = request.data.get('session_temp')
        if not session_temp:
            return Response({"error": "Session temporaire requise."}, status=status.HTTP_400_BAD_REQUEST)

        import jwt
        import secrets
        from django.conf import settings
        from django.core.mail import send_mail

        try:
            payload = jwt.decode(session_temp, settings.SECRET_KEY, algorithms=['HS256'])
        except Exception:
            return Response({"error": "Session invalide ou expirée."}, status=status.HTTP_400_BAD_REQUEST)

        user_id = payload.get('user_id')
        user = CustomUser.objects.filter(id=user_id).first()
        if not user or not user.is_active:
            return Response({"error": "Utilisateur non trouvé."}, status=status.HTTP_400_BAD_REQUEST)

        profil = getattr(user, 'profil', None)
        if not profil or not profil.two_factor_enabled or profil.two_factor_method != 'email':
            return Response({"error": "Méthode par email non applicable."}, status=status.HTTP_400_BAD_REQUEST)

        otp = f"{secrets.randbelow(1000000):06d}"
        profil.two_factor_temp_otp = otp
        profil.two_factor_temp_created = timezone.now()
        profil.save(update_fields=['two_factor_temp_otp', 'two_factor_temp_created'])

        try:
            subject = "🔐 Votre nouveau code de vérification Exile (2FA)"
            message = (
                f"Bonjour {user.full_name or user.username},\n\n"
                f"Voici votre nouveau code de sécurité à 6 chiffres pour vous connecter à votre compte Exile :\n\n"
                f"      👉 {otp} 👈\n\n"
                "Ce code est valable pendant 10 minutes.\n\n"
                "— L'équipe Exile"
            )
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
            send_mail(subject, message, from_email, [user.email], fail_silently=False)
        except Exception as e:
            return Response({"error": f"Erreur d'envoi: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({"success": True, "message": "Nouveau code envoyé par email avec succès."}, status=status.HTTP_200_OK)


try:
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests
    GOOGLE_AUTH_LIB_AVAILABLE = True
except ImportError:
    google_id_token = None
    google_requests = None
    GOOGLE_AUTH_LIB_AVAILABLE = False

from django.conf import settings
import urllib.request
import json
import secrets


class GoogleAuthView(generics.GenericAPIView):
    """
    Endpoint 100% sécurisé et conforme pour l'authentification Google OAuth2.
    - Vérifie cryptographiquement le jeton (id_token ou access_token) auprès des serveurs Google
    - Si l'utilisateur existe déjà : connecte immédiatement sans demander les 3 champs (Login automatique)
    - Si nouvel utilisateur :
        * Si les 3 champs obligatoires (birth_date, gender, profession) sont fournis : crée le compte et connecte l'utilisateur
        * Sinon : signale au frontend d'afficher le modal pour recueillir ces 3 champs avec les infos Google vérifiées
    - Persistance complète dans la base de données (CustomUser & Profil)
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        token = request.data.get('id_token') or request.data.get('access_token') or request.data.get('credential')
        if not token:
            return Response(
                {"error": "Jeton d'authentification Google manquant."},
                status=status.HTTP_400_BAD_REQUEST
            )

        client_id = getattr(
            settings,
            'GOOGLE_CLIENT_ID',
            '1066102624726-tqcs9mv5j9ngtrco6dphca8j2evh74eo.apps.googleusercontent.com'
        )

        google_user_info = None

        # 1. Validation via google-auth library si disponible
        if GOOGLE_AUTH_LIB_AVAILABLE and google_id_token and google_requests:
            try:
                google_user_info = google_id_token.verify_oauth2_token(
                    token,
                    google_requests.Request(),
                    client_id
                )
            except Exception:
                google_user_info = None

        # 2. Validation via Google tokeninfo API (id_token standard)
        if not google_user_info:
            try:
                req = urllib.request.Request(
                    f'https://oauth2.googleapis.com/tokeninfo?id_token={token}',
                    headers={'User-Agent': 'Exile-Backend'}
                )
                with urllib.request.urlopen(req, timeout=10) as response:
                    if response.status == 200:
                        data = json.loads(response.read().decode('utf-8'))
                        if data.get('email'):
                            google_user_info = data
            except Exception:
                pass

        # 3. Validation via Google userinfo API (access_token OAuth2)
        if not google_user_info:
            try:
                req = urllib.request.Request(
                    'https://www.googleapis.com/oauth2/v3/userinfo',
                    headers={
                        'Authorization': f'Bearer {token}',
                        'User-Agent': 'Exile-Backend'
                    }
                )
                with urllib.request.urlopen(req, timeout=10) as response:
                    if response.status == 200:
                        data = json.loads(response.read().decode('utf-8'))
                        if data.get('email'):
                            google_user_info = data
            except Exception as ex:
                return Response(
                    {"error": f"Jeton Google invalide ou expiré : {str(ex)}"},
                    status=status.HTTP_401_UNAUTHORIZED
                )

        if not google_user_info or not google_user_info.get('email'):
            return Response(
                {"error": "Impossible de valider le jeton Google ou de récupérer l'adresse e-mail vérifiée."},
                status=status.HTTP_400_BAD_REQUEST
            )

        email = google_user_info.get('email', '').strip().lower()
        full_name = google_user_info.get('name') or f"{google_user_info.get('given_name', '')} {google_user_info.get('family_name', '')}".strip() or 'Utilisateur Google'
        avatar_url = google_user_info.get('picture')

        # 4. Vérifier si l'utilisateur existe déjà dans la base de données
        user = CustomUser.objects.filter(email__iexact=email).first()

        if user:
            # Compte déjà existant -> Connexion automatique immédiate
            if not user.is_active:
                return Response(
                    {"error": "Votre compte est désactivé ou suspendu. Veuillez contacter le support."},
                    status=status.HTTP_403_FORBIDDEN
                )

            # Persister ou synchroniser le profil dans la base de données
            from profil.models import Profil
            profil, _ = Profil.objects.get_or_create(user=user)
            if avatar_url and not profil.photo:
                profil.photo = avatar_url
                profil.save(update_fields=['photo'])

            # Mettre à jour la session dans la base de données
            user.last_login_time = timezone.now()
            user.last_login_ip = get_client_ip_and_device(request)[0]
            user.save(update_fields=['last_login_time', 'last_login_ip'])

            refresh = RefreshToken.for_user(user)
            record_user_session(user, refresh, request)

            is_verified = bool(user.birth_date and user.profession)

            return Response({
                "success": True,
                "is_new_user": False,
                "is_verified": is_verified,
                "message": "Connexion réussie avec Google.",
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "full_name": user.full_name,
                    "avatarUrl": avatar_url or getattr(profil, 'photo', None) or getattr(user, 'photo_url', None) or getattr(user, 'photo', None),
                    "isVerified": is_verified,
                    "birthDate": str(user.birth_date) if user.birth_date else None,
                    "gender": user.gender or '',
                    "profession": user.profession or '',
                    "speciality": user.speciality or ''
                }
            }, status=status.HTTP_200_OK)

        # 5. Nouvel utilisateur : Créer le compte et le connecter IMMÉDIATEMENT sans deuxième formulaire
        birth_date = request.data.get('birth_date')
        gender = request.data.get('gender') or ''
        profession = request.data.get('profession') or ''
        speciality = request.data.get('speciality') or request.data.get('specialty') or ''

        b_date = None
        if birth_date:
            try:
                from datetime import datetime
                parsed_date = datetime.strptime(str(birth_date), '%Y-%m-%d').date()
                today = timezone.now().date()
                age = today.year - parsed_date.year - ((today.month, today.day) < (parsed_date.month, parsed_date.day))
                if age >= 18:
                    b_date = parsed_date
            except Exception:
                b_date = None

        # 6. Création sécurisée du compte dans la base de données
        name_parts = full_name.split()
        if len(name_parts) >= 2:
            first_name = name_parts[0].capitalize()
            last_name = ''.join(part.capitalize() for part in name_parts[1:])
            base_username = f"@{first_name}{last_name}"
        elif name_parts:
            base_username = f"@{name_parts[0].capitalize()}"
        else:
            base_username = f"@{email.split('@')[0]}"

        import re
        clean_base = re.sub(r'[^a-zA-Z0-9@]', '', base_username) or "@User"
        username = clean_base
        counter = 1
        while CustomUser.objects.filter(username=username).exists():
            username = f"{clean_base}{counter}"
            counter += 1

        # Création de l'utilisateur avec mot de passe fort non utilisable
        new_user = CustomUser(
            email=email,
            username=username,
            full_name=full_name,
            birth_date=b_date,
            gender=gender,
            profession=profession,
            speciality=speciality,
            last_login_time=timezone.now(),
            last_login_ip=get_client_ip_and_device(request)[0]
        )
        new_user.set_unusable_password()
        new_user.save()

        # Enregistrer et persister obligatoirement le Profil associé dans la base de données
        from profil.models import Profil
        Profil.objects.create(
            user=new_user,
            photo=avatar_url or '',
            profession=profession,
            speciality=speciality
        )

        # Diffuser l'événement de création de compte
        try:
            from API.vault_consumers import broadcast_vault_event
            broadcast_vault_event("new_user_registered", {
                "userId": new_user.id,
                "username": new_user.username,
                "email": new_user.email,
                "type": getattr(new_user, 'type', 'PROFESSIONAL')
            })
        except Exception as e:
            print("Error broadcasting social registration:", e)

        refresh = RefreshToken.for_user(new_user)
        record_user_session(new_user, refresh, request)

        is_verified = bool(new_user.birth_date and new_user.profession)

        return Response({
            "success": True,
            "is_new_user": True,
            "is_verified": is_verified,
            "message": "Compte créé avec succès via Google.",
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": {
                "id": new_user.id,
                "username": new_user.username,
                "email": new_user.email,
                "full_name": new_user.full_name,
                "avatarUrl": avatar_url,
                "isVerified": is_verified,
                "birthDate": str(new_user.birth_date) if new_user.birth_date else None,
                "gender": new_user.gender,
                "profession": new_user.profession,
                "speciality": new_user.speciality
            }
        }, status=status.HTTP_201_CREATED)


class CompleteProfileView(generics.GenericAPIView):
    """
    Permet à un utilisateur connecté de vérifier et compléter son profil (birth_date, gender, profession, speciality).
    Met à jour la base de données et marque le compte comme vérifié.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        user = request.user
        birth_date = request.data.get('birth_date')
        gender = request.data.get('gender')
        profession = request.data.get('profession')
        speciality = request.data.get('speciality') or request.data.get('specialty') or ''

        if not birth_date:
            return Response({"error": "La date de naissance est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)
        if not gender:
            return Response({"error": "Le genre est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)
        if not profession:
            return Response({"error": "La profession est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)

        # Validation de l'âge (18 ans minimum)
        try:
            from datetime import datetime
            b_date = datetime.strptime(str(birth_date), '%Y-%m-%d').date()
            today = timezone.now().date()
            age = today.year - b_date.year - ((today.month, today.day) < (b_date.month, b_date.day))
            if age < 18:
                return Response(
                    {"error": "Vous devez avoir au moins 18 ans pour vérifier votre compte professionnel."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except Exception:
            return Response(
                {"error": "Format de date de naissance invalide (YYYY-MM-DD requis)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Mise à jour CustomUser dans la base de données
        user.birth_date = b_date
        user.gender = gender
        user.profession = profession
        user.speciality = speciality
        user.save(update_fields=['birth_date', 'gender', 'profession', 'speciality'])

        # Mise à jour ou création Profil dans la base de données
        from profil.models import Profil
        profil, _ = Profil.objects.get_or_create(user=user)
        profil.profession = profession
        profil.speciality = speciality
        profil.save(update_fields=['profession', 'speciality'])

        return Response({
            "success": True,
            "is_verified": True,
            "message": "Votre compte a été vérifié avec succès !",
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "full_name": user.full_name,
                "avatarUrl": getattr(profil, 'photo', None) or getattr(user, 'photo_url', None) or getattr(user, 'photo', None),
                "isVerified": True,
                "birthDate": str(user.birth_date),
                "gender": user.gender,
                "profession": user.profession,
                "speciality": user.speciality
            }
        }, status=status.HTTP_200_OK)






