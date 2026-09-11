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
