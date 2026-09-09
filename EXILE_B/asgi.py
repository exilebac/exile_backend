"""
ASGI config for EXILE_B project — WebSocket + HTTP via Django Channels.
"""

import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'EXILE_B.settings')
django.setup()

from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from conversations.routing import websocket_urlpatterns as chat_websocket_urlpatterns
from API.routing import websocket_urlpatterns as vault_websocket_urlpatterns

combined_websocket_urlpatterns = chat_websocket_urlpatterns + vault_websocket_urlpatterns

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": URLRouter(combined_websocket_urlpatterns),
})

