from django.db import models
from django.conf import settings

class Evenement(models.Model):
    FORMAT_CHOICES = [
        ('online', 'En ligne'),
        ('virtual', 'En ligne'),
        ('presentiel', 'Présentiel'),
        ('in-person', 'Présentiel'),
        ('hybrid', 'Hybride'),
    ]
    CATEGORY_CHOICES = [
        ('technology', 'Technologie'),
        ('tech', 'Technologie'),
        ('business', 'Business'),
        ('design', 'Design'),
        ('marketing', 'Marketing'),
        ('finance', 'Finance'),
        ('health', 'Santé'),
        ('law', 'Droit'),
        ('education', 'Education'),
        ('autre', 'Autre'),
        ('other', 'Autre'),
    ]
    STATUS_CHOICES = [
        ('publier', 'Publier'),
        ('published', 'Publié'),
        ('brouillon', 'Brouillon'),
        ('draft', 'Brouillon'),
        ('live', 'Live'),
        ('termine', 'Terminé'),
        ('completed', 'Terminé'),
        ('cancelled', 'Annulé'),
    ]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='evenements')
    cover = models.ImageField(upload_to='event_covers/', blank=True, null=True)
    name = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    date_debut = models.DateTimeField()
    date_fin = models.DateTimeField()
    format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default='online')
    categorie = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='autre')
    capacite = models.PositiveIntegerField(default=100)
    image = models.ImageField(upload_to='event_images/', blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='brouillon')
    created_at = models.DateTimeField(auto_now_add=True)

    # Live & Streaming additions
    is_live = models.BooleanField(default=False)
    live_room_name = models.CharField(max_length=255, blank=True, null=True)
    actual_started_at = models.DateTimeField(null=True, blank=True)
    actual_ended_at = models.DateTimeField(null=True, blank=True)
    auto_start_on_schedule = models.BooleanField(default=True)
    replay_url = models.URLField(blank=True, null=True)
    recording_file = models.FileField(upload_to='event_recordings/', blank=True, null=True)
    views_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.title


class EventRegistration(models.Model):
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name='registrations')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='event_registrations')
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('evenement', 'user')
        ordering = ['-registered_at']

    def __str__(self):
        return f"{self.user.username} - {self.evenement.title}"


class EventTicket(models.Model):
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name='tickets')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    quantity = models.PositiveIntegerField(default=100)
    sold = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.evenement.title} - {self.name} ({self.price}$)"


class LiveMessage(models.Model):
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name='live_messages')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    text = models.TextField()
    is_host = models.BooleanField(default=False)
    is_speaker = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.user.username}: {self.text[:30]}"


class EventRating(models.Model):
    evenement = models.ForeignKey(Evenement, on_delete=models.CASCADE, related_name='ratings')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    score = models.PositiveSmallIntegerField(default=5)
    feedback = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('evenement', 'user')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} - {self.score} on {self.evenement.title}"

