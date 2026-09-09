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


class VaultAuditLog(models.Model):
    action = models.CharField(max_length=60)  # 'ban', 'suspend', 'activate', 'reset_password', 'merge_accounts', 'direct_message', 'toggle_badge'
    admin_ip = models.GenericIPAddressField(null=True, blank=True)
    target_user_id = models.CharField(max_length=60, blank=True, default="")
    target_username = models.CharField(max_length=150, blank=True, default="")
    reason = models.TextField(blank=True, default="")
    metadata = models.TextField(blank=True, default="")  # JSON payload
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "vault_audit_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} on {self.target_username} ({self.created_at})"


class VaultSuspension(models.Model):
    user_id = models.CharField(max_length=60, db_index=True)
    suspended_until = models.DateTimeField(null=True, blank=True)  # None = ban or indefinite
    duration = models.CharField(max_length=20, default="7d")
    reason = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "vault_suspensions"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Suspension for user {self.user_id} until {self.suspended_until}"


class VaultTrashItem(models.Model):
    item_type = models.CharField(max_length=50, default="banned_pro")  # 'banned_pro', 'deleted_pro_profile', 'deleted_pro_content'
    item_id = models.CharField(max_length=100, db_index=True)
    title = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=255, blank=True, default="")
    details = models.TextField(blank=True, default="")  # JSON string
    reason = models.TextField(blank=True, default="")
    deleted_by = models.CharField(max_length=100, default="admin")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "vault_trash_items"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.item_type}] {self.title} ({self.created_at})"


class ContentReport(models.Model):
    REPORT_TYPES = [
        ('video', 'Vidéo'),
        ('comment', 'Commentaire'),
        ('user', 'Utilisateur'),
        ('other', 'Autre'),
    ]
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('resolved', 'Résolu'),
        ('dismissed', 'Rejeté'),
    ]
    report_uuid = models.CharField(max_length=120, unique=True, db_index=True)
    reporter_uuid = models.CharField(max_length=120, blank=True, default="")
    reporter_username = models.CharField(max_length=150, blank=True, default="")
    target_type = models.CharField(max_length=50, choices=REPORT_TYPES, default="video")
    target_id = models.CharField(max_length=120, db_index=True)
    target_title = models.CharField(max_length=255, blank=True, default="")
    target_preview_url = models.TextField(blank=True, default="")
    target_author_id = models.CharField(max_length=120, blank=True, default="")
    target_author_name = models.CharField(max_length=150, blank=True, default="")
    category = models.CharField(max_length=50, default="inappropriate")  # spam, harassment, inappropriate, copyright, scam
    reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default="pending")
    admin_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "vault_content_reports"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Report {self.report_uuid} on {self.target_type} {self.target_id} ({self.status})"


class ScheduledBroadcast(models.Model):
    campaign_id = models.CharField(max_length=120, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    message = models.TextField()
    target_type = models.CharField(max_length=50, default="all")  # all, profession, region, inactive
    target_filter = models.CharField(max_length=100, blank=True, default="")
    scheduled_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=50, default="pending")  # pending, sent, cancelled
    sent_at = models.DateTimeField(null=True, blank=True)
    total_recipients = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "vault_scheduled_broadcasts"
        ordering = ["-scheduled_at"]

    def __str__(self):
        return f"ScheduledBroadcast {self.campaign_id} - {self.title} at {self.scheduled_at} ({self.status})"

