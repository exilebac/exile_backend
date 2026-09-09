from django.db import models
from django.conf import settings

class Profil(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    photo = models.CharField(max_length=500, blank=True, null=True)  # Stocke le nom du fichier Supabase
    bio = models.TextField(blank=True)
    location = models.CharField(max_length=255, blank=True)
    website = models.URLField(blank=True)
    profession = models.CharField(max_length=255, blank=True)
    speciality = models.CharField(max_length=255, blank=True)
    banner = models.CharField(max_length=500, blank=True, null=True)  # Stocke le nom du fichier Supabase
    
    # Paramètres de confidentialité & sécurité
    who_can_contact = models.CharField(
        max_length=20, 
        default='everyone',
        choices=[
            ('everyone', 'Tout le monde'),
            ('followers', 'Abonnés uniquement'),
            ('verified_pro', 'Professionnels vérifiés'),
            ('nobody', 'Personne')
        ]
    )
    is_online_visible = models.BooleanField(default=True)
    profile_visibility = models.CharField(
        max_length=20,
        default='public',
        choices=[
            ('public', 'Public'),
            ('members', 'Membres uniquement'),
            ('private', 'Privé')
        ]
    )
    two_factor_enabled = models.BooleanField(default=False)
    two_factor_method = models.CharField(
        max_length=20,
        default='totp',
        choices=[
            ('totp', 'TOTP Authenticator'),
            ('email', 'Email OTP')
        ]
    )
    two_factor_secret = models.CharField(max_length=64, blank=True, null=True)
    two_factor_temp_otp = models.CharField(max_length=10, blank=True, null=True)
    two_factor_temp_created = models.DateTimeField(blank=True, null=True)
    
    # Préférences de notifications réelles
    notif_email = models.BooleanField(default=True)
    notif_push = models.BooleanField(default=True)
    notif_in_app = models.BooleanField(default=True)
    notif_frequency = models.CharField(
        max_length=20,
        default='immediate',
        choices=[
            ('immediate', 'Immédiat'),
            ('daily', 'Quotidien'),
            ('weekly', 'Hebdomadaire')
        ]
    )
    
    # Préférences régionales & i18n
    language = models.CharField(max_length=10, default='fr')
    timezone = models.CharField(max_length=50, default='America/New_York')

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Profil de {self.user.username}"

class Skill(models.Model):
    CATEGORY_CHOICES = [
        ('technical', 'Technique'),
        ('soft', 'Soft Skills'),
        ('language', 'Langue'),
        ('communication', 'Communication'),
        ('management', 'Management'),
        ('other', 'Autre'),
    ]
    
    LEVEL_CHOICES = [
        ('beginner', 'Débutant'),
        ('intermediate', 'Intermédiaire'),
        ('advanced', 'Avancé'),
        ('expert', 'Expert'),
    ]
    
    profile = models.ForeignKey(Profil, on_delete=models.CASCADE, related_name='skills')
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='other')
    level = models.CharField(max_length=20, choices=LEVEL_CHOICES, default='intermediate')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.name} ({self.get_level_display()})"
