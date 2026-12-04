from django.db import models
from django.conf import settings

class Video(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    file = models.CharField(max_length=500)  # Stocke le nom du fichier Supabase
    cover = models.CharField(max_length=500, blank=True, null=True)  # Stocke le nom du fichier cover Supabase
    created_at = models.DateTimeField(auto_now_add=True)
    is_public = models.BooleanField(default=True)
    allow_comments = models.BooleanField(default=True)
    views = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.title

class VideoLike(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='video_likes')
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name='likes_set')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'video'], name='unique_user_video_like')
        ]
        indexes = [
            models.Index(fields=['video', 'user']),
        ]

    def __str__(self):
        return f"{self.user} likes {self.video}"

class VideoDislike(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='video_dislikes')
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name='dislikes_set')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'video'], name='unique_user_video_dislike')
        ]
        indexes = [
            models.Index(fields=['video', 'user']),
        ]

    def __str__(self):
        return f"{self.user} dislikes {self.video}"

class VideoView(models.Model):
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name='video_views')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='video_views')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    session_key = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['video', 'user', 'created_at']),
            models.Index(fields=['video', 'ip_address', 'created_at']),
        ]

    def __str__(self):
        return f"View on {self.video} at {self.created_at}"


class VideoShare(models.Model):
    """
    Enregistre chaque partage d'une vidéo par un utilisateur.
    Quand un utilisateur B partage une vidéo, les abonnés de B voient cette vidéo dans leur fil.
    """
    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name='shares_set')
    shared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='shared_videos'
    )
    shared_at = models.DateTimeField(auto_now_add=True)
    note = models.TextField(blank=True, default='')  # Commentaire optionnel lors du partage

    class Meta:
        # Un utilisateur ne peut partager la même vidéo qu'une seule fois
        constraints = [
            models.UniqueConstraint(fields=['video', 'shared_by'], name='unique_user_video_share')
        ]
        indexes = [
            models.Index(fields=['shared_by', 'shared_at']),
            models.Index(fields=['video', 'shared_by']),
        ]
        ordering = ['-shared_at']

    def __str__(self):
        return f"{self.shared_by.username} shared '{self.video.title}' at {self.shared_at}"
