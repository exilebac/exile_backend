from django.db import models

class PubliciteCampagne(models.Model):
    ad_id = models.CharField(max_length=100, unique=True)
    brand_name = models.CharField(max_length=255)
    brand_initials = models.CharField(max_length=10, blank=True)
    brand_color = models.CharField(max_length=50, default="#2563eb")
    brand_logo = models.TextField(blank=True, default="")
    tagline = models.CharField(max_length=255, blank=True, default="")
    description = models.TextField(blank=True, default="")
    cta_label = models.CharField(max_length=100, default="Visiter")
    cta_url = models.URLField(max_length=500, default="https://")
    cta_text_color = models.CharField(max_length=50, default="#ffffff")
    cta_bg_color = models.CharField(max_length=50, default="#FF6B00")
    bg_type = models.CharField(max_length=20, default="gradient") # color, gradient, media
    bg_color = models.CharField(max_length=50, blank=True, default="")
    gradient = models.CharField(max_length=100, blank=True, default="from-blue-600 to-indigo-700")
    bg_media_url = models.TextField(blank=True, default="") # image, GIF, or video
    category = models.CharField(max_length=100, default="Entreprise")
    budget = models.DecimalField(max_digits=12, decimal_places=2, default=1000)
    currency = models.CharField(max_length=10, default="HTG")
    exchange_rate = models.CharField(max_length=100, blank=True, default="")
    target_views = models.PositiveIntegerField(default=10000)
    impressions = models.PositiveIntegerField(default=0)
    clicks = models.PositiveIntegerField(default=0)
    spent = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, default="active") # active, paused, ended
    start_date = models.CharField(max_length=50, blank=True, default="")
    end_date = models.CharField(max_length=50, blank=True, default="")
    target_audience = models.CharField(max_length=20, default="all") # "all" ou "interests"
    target_interests = models.TextField(blank=True, default="") # tags séparés par virgules
    user_uuid = models.CharField(max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "publicite_campagne"
        ordering = ["-created_at"]

    def __str__(self):
        return self.brand_name

class ExileNotification(models.Model):
    notif_id = models.CharField(max_length=120, unique=True, primary_key=True)
    user_uuid = models.CharField(max_length=120, blank=True, default="")
    type = models.CharField(max_length=50, default="system")
    title = models.CharField(max_length=255)
    message = models.TextField()
    icon_url = models.TextField(blank=True, default="")
    action_button = models.TextField(blank=True, default="") # JSON { label, actionUrl }
    data_payload = models.TextField(blank=True, default="") # JSON
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "exile_notifications"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title
