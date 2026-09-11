from django.urls import re_path
from . import vault_consumers

websocket_urlpatterns = [
    re_path(r'^ws/vault/live-events/?$', vault_consumers.VaultLiveEventsConsumer.as_asgi()),
    re_path(r'^ws/presence/?$', vault_consumers.UserPresenceConsumer.as_asgi()),
]
