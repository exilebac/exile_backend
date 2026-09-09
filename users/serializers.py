import re
from rest_framework import serializers
from .models import CustomUser
from django.utils import timezone

class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    gender = serializers.CharField(required=False, allow_blank=True)
    username = serializers.CharField(required=False, allow_blank=True)

    
    uuid = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = [
            'id', 'uuid', 'full_name', 'username', 'email', 'password', 'confirm_password',
            'phone_number', 'birth_date', 'gender', 'profession', 'speciality', 'country', 'city',
            'last_login_time', 'last_login_ip'
        ]
        read_only_fields = ['last_login_time', 'last_login_ip']

    def get_uuid(self, obj):
        return str(obj.id)

    def validate_password(self, value):
        # Validation simplifiée: min 8 caractères
        if len(value) < 8:
            raise serializers.ValidationError(
                "Le mot de passe doit contenir au moins 8 caractères."
            )
        return value

    def validate(self, data):
        # Valider qu'au moins email ou phone_number est fourni
        email = data.get('email', '').strip()
        phone_number = data.get('phone_number', '').strip()
        
        if not email and not phone_number:
            raise serializers.ValidationError("Vous devez fournir un email ou un numéro de téléphone.")
        
        # Vérification des doublons email
        if email and CustomUser.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": "Cette adresse e-mail est déjà associée à un compte."})

        # Vérification des doublons téléphone
        if phone_number and CustomUser.objects.filter(phone_number=phone_number).exists():
            raise serializers.ValidationError({"phone_number": "Ce numéro de téléphone est déjà associé à un compte."})
        
        if data['password'] != data['confirm_password']:
            raise serializers.ValidationError("Les mots de passe ne correspondent pas.")
        
        birth_date = data.get('birth_date')
        if birth_date and (timezone.now().date().year - birth_date.year) < 18:
            raise serializers.ValidationError("Vous devez avoir au moins 18 ans.")
        return data
    
   
    def create(self, validated_data):
      validated_data.pop('confirm_password')
      password = validated_data.pop('password')

      # Générer username automatiquement basé sur full_name (Format: @NomPrenom en CamelCase)
      if 'username' not in validated_data or not validated_data['username']:
          full_name = validated_data.get('full_name', '').strip()
          name_parts = full_name.split()
          if len(name_parts) >= 2:
              first_name = name_parts[0].capitalize()
              last_name = ''.join(part.capitalize() for part in name_parts[1:])
              username = f"@{first_name}{last_name}"
          elif name_parts:
              username = f"@{name_parts[0].capitalize()}"
          else:
              username = "@User"

          # Nettoyer: retirer caractères spéciaux sauf @
          username = re.sub(r'[^a-zA-Z0-9@]', '', username)

          # Ajouter un suffixe numérique si le username existe déjà
          base_username = username
          counter = 1
          while CustomUser.objects.filter(username=username).exists():
              username = f"{base_username}{counter}"
              counter += 1
          validated_data['username'] = username

      user = CustomUser(**validated_data)
      user.set_password(password)   # ✅ mot de passe hashé
      user.save()
      return user
    
    def update(self, instance, validated_data):
       password = validated_data.pop('password', None)
       if password:
        instance.set_password(password)
       return super().update(instance, validated_data)


from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.db.models import Q

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Serializer de connexion robuste et rapide :
    - Accepte username avec @ ou sans @ (insensible à la casse)
    - Accepte l'adresse email (insensible à la casse)
    - Retourne les tokens JWT + les informations utilisateur
    """
    def validate(self, attrs):
        raw_username = attrs.get('username', '').strip()
        password = attrs.get('password', '')

        if not raw_username or not password:
            raise serializers.ValidationError({"detail": "Nom d'utilisateur/email et mot de passe requis."})

        clean_user = raw_username.lstrip('@').strip()
        normalized_user = clean_user.replace(' ', '_')
        spaced_user = clean_user.replace('_', ' ')
        clean_phone_digits = re.sub(r'\D', '', raw_username)

        query = (
            Q(username__iexact=raw_username) |
            Q(username__iexact=f"@{clean_user}") |
            Q(username__iexact=clean_user) |
            Q(username__iexact=f"@{normalized_user}") |
            Q(username__iexact=normalized_user) |
            Q(username__iexact=f"@{spaced_user}") |
            Q(username__iexact=spaced_user) |
            Q(full_name__iexact=raw_username) |
            Q(email__iexact=raw_username) |
            Q(phone_number__iexact=raw_username)
        )
        if clean_phone_digits and len(clean_phone_digits) >= 6:
            query |= (
                Q(phone_number__iexact=f"+{clean_phone_digits}") |
                Q(phone_number__icontains=clean_phone_digits)
            )

        user = CustomUser.objects.filter(query).first()

        if user and user.check_password(password):
            if not user.is_active:
                from API.models import VaultSuspension
                active_susp = VaultSuspension.objects.filter(user_id=str(user.id), is_active=True).first()
                if active_susp:
                    until_formatted = active_susp.suspended_until.strftime("%d/%m/%Y à %H:%M") if active_susp.suspended_until else None
                    if active_susp.duration == "permanent" or not until_formatted:
                        reason_txt = active_susp.reason or "Non-respect répété des règles de la plateforme."
                        raise serializers.ValidationError({
                            "detail": f"[COMPTE BANNI DEFINITIVEMENT] : Votre compte a fait l'objet d'un bannissement définitif. Motif : {reason_txt}"
                        })
                    else:
                        reason_txt = active_susp.reason or "Non-respect des règles de la communauté."
                        raise serializers.ValidationError({
                            "detail": f"[COMPTE SUSPENDU] : Votre compte est suspendu temporairement jusqu'au {until_formatted}. Motif : {reason_txt}"
                        })
                else:
                    raise serializers.ValidationError({
                        "detail": "[COMPTE DESACTIVE] : Compte désactivé par l'administration EXILE. Veuillez contacter le support."
                    })

            profil = getattr(user, 'profil', None)
            if profil and profil.two_factor_enabled:
                import jwt
                import secrets
                import datetime
                from django.conf import settings
                from django.core.mail import send_mail

                temp_payload = {
                    'user_id': user.id,
                    'type': '2fa_temp',
                    'exp': int((timezone.now() + datetime.timedelta(minutes=10)).timestamp())
                }
                session_temp = jwt.encode(temp_payload, settings.SECRET_KEY, algorithm='HS256')
                if isinstance(session_temp, bytes):
                    session_temp = session_temp.decode('utf-8')

                if profil.two_factor_method == 'email':
                    otp = f"{secrets.randbelow(1000000):06d}"
                    profil.two_factor_temp_otp = otp
                    profil.two_factor_temp_created = timezone.now()
                    profil.save(update_fields=['two_factor_temp_otp', 'two_factor_temp_created'])

                    if user.email and '@' in user.email:
                        try:
                            subject = "🔐 Votre code de vérification Exile (2FA)"
                            message = (
                                f"Bonjour {user.full_name or user.username},\n\n"
                                f"Voici votre code de sécurité à 6 chiffres pour vous connecter à votre compte Exile :\n\n"
                                f"      👉 {otp} 👈\n\n"
                                "Ce code est valable pendant 10 minutes. Ne le partagez avec personne.\n\n"
                                "— L'équipe Exile"
                            )
                            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')
                            send_mail(subject, message, from_email, [user.email], fail_silently=True)
                        except Exception:
                            pass

                email = user.email or ""
                masked_email = ""
                if '@' in email:
                    parts = email.split('@')
                    prefix = parts[0][:2] if len(parts[0]) >= 2 else parts[0]
                    masked_email = f"{prefix}***@{parts[1]}"

                return {
                    'requires_2fa': True,
                    'session_temp': session_temp,
                    'two_factor_method': profil.two_factor_method,
                    'email_masked': masked_email,
                }

            refresh = self.get_token(user)
            user.last_login_time = timezone.now()
            user.save(update_fields=['last_login_time'])

            return {
                'refresh': str(refresh),
                'access': str(refresh.access_token),
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'full_name': user.full_name,
                }
            }

        raise serializers.ValidationError({"detail": "Identifiants incorrects. Vérifiez votre nom d'utilisateur ou mot de passe."})

