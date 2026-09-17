from django.contrib import admin
from .models import Video, VideoLike, VideoDislike, VideoView, VideoShare

@admin.register(VideoShare)
class VideoShareAdmin(admin.ModelAdmin):
    list_display = ['shared_by', 'video', 'shared_at', 'note']
    list_filter = ['shared_at']
    search_fields = ['shared_by__username', 'video__title']
    ordering = ['-shared_at']

@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ['title', 'owner', 'is_public', 'views', 'created_at']
    list_filter = ['is_public', 'created_at']
    search_fields = ['title', 'owner__username']
