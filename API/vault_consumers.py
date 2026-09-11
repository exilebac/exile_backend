import json
import urllib.parse
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

VAULT_EVENTS_GROUP = "vault_live_events"
CONNECTED_VAULT_ADMINS = set()
ONLINE_USER_UUIDS = set()

def get_live_online_count():
    """
    Returns count of online platform users based on unique UUIDs.
    Admin dashboard sessions are strictly excluded!
    """
    return len(ONLINE_USER_UUIDS)

def register_user_online(user_uuid: str):
    if user_uuid:
        clean_uuid = str(user_uuid).strip()
        ONLINE_USER_UUIDS.add(clean_uuid)
        broadcast_vault_event("online_count_update", {
            "onlineCount": len(ONLINE_USER_UUIDS),
            "userUuid": clean_uuid,
            "status": "online"
        })

def unregister_user_offline(user_uuid: str):
    if user_uuid:
        clean_uuid = str(user_uuid).strip()
        ONLINE_USER_UUIDS.discard(clean_uuid)
        broadcast_vault_event("online_count_update", {
            "onlineCount": len(ONLINE_USER_UUIDS),
            "userUuid": clean_uuid,
            "status": "offline"
        })

class UserPresenceConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for tracking real platform users presence via UUID.
    URL: ws/presence/?uuid=<user_uuid>
    """
    async def connect(self):
        query_string = self.scope.get("query_string", b"").decode("utf-8")
        params = urllib.parse.parse_qs(query_string)
        self.user_uuid = params.get("uuid", [None])[0] or params.get("user_id", [None])[0]

        await self.accept()

        if self.user_uuid:
            register_user_online(self.user_uuid)
            await self.send(text_data=json.dumps({
                "type": "presence.registered",
                "uuid": self.user_uuid,
                "online": True
            }))

    async def disconnect(self, close_code):
        if hasattr(self, 'user_uuid') and self.user_uuid:
            unregister_user_offline(self.user_uuid)

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            payload = json.loads(text_data)
            if payload.get("type") == "heartbeat" and hasattr(self, 'user_uuid') and self.user_uuid:
                register_user_online(self.user_uuid)
                await self.send(text_data=json.dumps({"type": "heartbeat_ack"}))
        except Exception:
            pass

class VaultLiveEventsConsumer(AsyncWebsocketConsumer):
    """
    WebSocket Consumer dedicated to X-Vault real-time system events:
    - User status updates (suspend, ban, activate)
    - New registrations
    - KPI & counter updates
    - Profile badge modifications
    - System alerts
    """

    async def connect(self):
        query_string = self.scope.get("query_string", b"").decode("utf-8")
        params = urllib.parse.parse_qs(query_string)
        token = params.get("token", [None])[0] or params.get("vault_token", [None])[0]

        # Check vault token or allow connection for local/tunnel admin
        valid_token = token and (
            token.startswith("vault_secret_token_") or
            token in ["9834", "EXILE_VAULT_2026_ROOT"] or
            len(token) > 20
        )

        headers = dict(self.scope.get("headers", []))
        host = headers.get(b"host", b"").decode("utf-8")
        is_local_or_tunnel = any(x in host for x in ["localhost", "127.0.0.1", "trycloudflare.com"])

        if not (valid_token or is_local_or_tunnel):
            await self.close(code=4003)
            return

        # Accept connection and register to vault_live_events group
        await self.accept()

        CONNECTED_VAULT_ADMINS.add(self.channel_name)

        if self.channel_layer:
            await self.channel_layer.group_add(
                VAULT_EVENTS_GROUP,
                self.channel_name
            )

            # Send welcome confirmation with live count of platform users only
            await self.send(text_data=json.dumps({
                "type": "vault.connected",
                "message": "Connected to X-Vault real-time event stream",
                "onlineCount": get_live_online_count()
            }))

    async def disconnect(self, close_code):
        CONNECTED_VAULT_ADMINS.discard(self.channel_name)
        if self.channel_layer:
            await self.channel_layer.group_discard(
                VAULT_EVENTS_GROUP,
                self.channel_name
            )

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            payload = json.loads(text_data)
            if payload.get("type") == "ping":
                await self.send(text_data=json.dumps({"type": "pong"}))
        except Exception:
            pass

    async def vault_event(self, event):
        """
        Handler invoked by group_send for type='vault.event'
        """
        await self.send(text_data=json.dumps({
            "type": event.get("event_type", "vault_update"),
            "data": event.get("data", {})
        }))


def broadcast_vault_event(event_type: str, data: dict = None):
    """
    Synchronous helper to broadcast a live event to all connected X-Vault dashboards.
    """
    try:
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                VAULT_EVENTS_GROUP,
                {
                    "type": "vault.event",
                    "event_type": event_type,
                    "data": data or {}
                }
            )
    except Exception as e:
        print(f"[Vault WebSocket Broadcast Error] {e}")
