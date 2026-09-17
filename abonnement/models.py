from django.db import models
from django.conf import settings
from accueil.models import Video

class Abonnement(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='abonnements_faits')
    professionnel = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='abonnes', on_delete=models.CASCADE)
    notifications_enabled = models.BooleanField(default=True)
    is_vip = models.BooleanField(default=False)
    vip_tier = models.CharField(max_length=50, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'professionnel'], name='unique_user_professionnel_abonnement')
        ]
        indexes = [
            models.Index(fields=['user', 'professionnel']),
        ]

    def __str__(self):
        return f"{self.user} abonné à {self.professionnel}"

class Favoris(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favoris_videos')
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name='favorited_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'video'], name='unique_user_video_favoris')
        ]
        indexes = [
            models.Index(fields=['user', 'video']),
        ]

    def __str__(self):
        return f"{self.user} favori {self.video}"


class PaiementManuel(models.Model):
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('approved', 'Approuvé'),
        ('rejected', 'Rejeté'),
    ]
    METHOD_CHOICES = [
        ('natcash', 'Natcash'),
        ('moncash', 'MonCash'),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='paiements_manuels')
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='natcash')
    recipient_name = models.CharField(max_length=150, default='EXILE PLATEFORME')
    amount_htg = models.DecimalField(max_digits=10, decimal_places=2, default=2895.00)
    amount_usd = models.DecimalField(max_digits=10, decimal_places=2, default=20.00)
    sender_phone = models.CharField(max_length=35)
    transaction_id = models.CharField(max_length=100, unique=True)
    screenshot = models.CharField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    delay_hours = models.PositiveIntegerField(default=4)
    admin_notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    validated_at = models.DateTimeField(null=True, blank=True)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='paiements_manuels_valides')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.method.upper()} - {self.transaction_id} - {self.user.username} ({self.status})"

