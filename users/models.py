from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from datetime import timedelta, date

class CustomUser(AbstractUser):
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=20, blank=True, null=True)

    profession = models.CharField(max_length=100, blank=True, null=True)
    speciality = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)

    last_name_update = models.DateTimeField(null=True, blank=True)
    last_profession_update = models.DateTimeField(null=True, blank=True)
    last_login_time = models.DateTimeField(null=True, blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)

    USERNAME_FIELD = 'username'   # ✅ Fòse JWT itilize username
    REQUIRED_FIELDS = []  # Email et phone_number sont optionnels

    def save(self, *args, **kwargs):
        # username otomatik si pa defini
        if not self.username:
            self.username = f"@{self.full_name.lower().replace(' ', '_')}"
        super().save(*args, **kwargs)

    def is_adult(self):
        return (date.today().year - self.birth_date.year) >= 18

    def can_update_name(self):
        return not self.last_name_update or timezone.now() - self.last_name_update > timedelta(days=30)

    def can_update_profession(self):
        return not self.last_profession_update or timezone.now() - self.last_profession_update > timedelta(days=30)

    def __str__(self):
        return self.username


class UserSession(models.Model):
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='active_user_sessions')
    refresh_token_jti = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    device_name = models.CharField(max_length=255, default='Appareil inconnu')
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    location = models.CharField(max_length=255, default='Emplacement inconnu')
    last_activity = models.DateTimeField(default=timezone.now)
    is_revoked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-last_activity']

    def __str__(self):
        status_str = "Révocé" if self.is_revoked else "Actif"
        return f"{self.user.username} - {self.device_name} ({status_str})"


class EmailVerificationToken(models.Model):
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='email_verification_tokens')
    new_email = models.EmailField()
    token = models.CharField(max_length=128, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_used = models.BooleanField(default=False)

    def is_valid(self):
        # Valable 1 heure (3600 secondes)
        if self.is_used:
            return False
        return (timezone.now() - self.created_at).total_seconds() < 3600

    def __str__(self):
        return f"Changement email pour {self.user.username} -> {self.new_email}"

class BugReport(models.Model):
    CATEGORY_CHOICES = [
        ('video', 'Vidéos / Lecteur multimédia'),
        ('login', 'Connexion / Sécurité / Authentification'),
        ('audio', 'Audio / Son des vidéos'),
        ('display', 'Affichage / Interface / Langue'),
        ('other', 'Autre dysfonctionnement'),
    ]

    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='bug_reports')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='video')
    subject = models.CharField(max_length=255)
    description = models.TextField()
    url = models.URLField(max_length=500, blank=True, null=True)
    user_agent = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20, default='open')  # open, in_progress, resolved
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.category}] {self.subject} - {self.user.username if self.user else 'Anonyme'}"
