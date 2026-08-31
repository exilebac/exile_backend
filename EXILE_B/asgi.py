"""
ASGI config for EXILE_B project — WebSocket + HTTP via Django Channels.
"""

import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'EXILE_B.settings')
django.setup()

from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from conversations.routing import websocket_urlpatterns

# NOTE: AllowedHostsOriginValidator removed for dev — frontend runs on
# localhost:3000 which is a different port than ALLOWED_HOSTS checks against.
# In production, add proper origin validation via a custom middleware.
application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": URLRouter(websocket_urlpatterns),
})
