import json
import logging
from collections import defaultdict
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

User = get_user_model()
logger = logging.getLogger(__name__)

# In-memory storage for active live room rosters
# Key: room_group_name -> Value: dict of {channel_name: participant_data}
ROOM_ROSTERS = defaultdict(dict)


class LiveConsumer(AsyncWebsocketConsumer):
    """
    WebSocket Consumer for real-time live streaming:
    - WebRTC signaling (P2P mesh offer/answer/candidates)
    - Real-time live chat with DB persistence
    - Floating animated reactions
    - Hand raising & stage controls (speaker promotion)
    - Connected viewer count & presence roster
    - Host stream management & moderation
    """

    async def connect(self):
        try:
            import re
            raw_event_id = str(self.scope['url_route']['kwargs']['event_id'])
            self.event_id = raw_event_id
            sanitized_id = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', raw_event_id)
            self.room_group_name = f'live_{sanitized_id}'

            # Accept connection first
            await self.accept()

            # 1. Authenticate user from JWT query param if present
            token_str = self._get_token_from_scope()
            self.user = None
            if token_str:
                self.user = await self._get_user_from_token(token_str)

            if self.user:
                self.user_id = str(self.user.id)
                self.username = self.user.username
                self.full_name = getattr(self.user, 'full_name', '') or self.user.username
                self.avatar_url = await self._get_user_avatar(self.user)
            else:
                anon_suffix = self.channel_name[-4:] if len(self.channel_name) >= 4 else "001"
                self.user_id = f"anon_{anon_suffix}"
                self.username = f"Spectateur_{anon_suffix}"
                self.full_name = "Spectateur"
                self.avatar_url = None

            # 2. Check if this user is the Host (event owner or staff)
            self.is_host = await self._is_host(self.user, self.event_id)
            self.is_speaker = self.is_host

            # 3. Add to channel layer group
            if self.channel_layer:
                await self.channel_layer.group_add(
                    self.room_group_name,
                    self.channel_name
                )

            # 4. Register in active roster
            participant_data = {
                'channel_name': self.channel_name,
                'id': self.user_id,
                'username': self.username,
                'name': self.full_name,
                'avatar': self.avatar_url,
                'isHost': self.is_host,
                'isSpeaker': self.is_speaker,
                'isHandRaised': False,
            }
            ROOM_ROSTERS[self.room_group_name][self.channel_name] = participant_data
            roster_list = list(ROOM_ROSTERS[self.room_group_name].values())
            viewer_count = len(roster_list)

            # 5. Send welcome message to newly connected user with full room state
            await self.send(text_data=json.dumps({
                'type': 'live.welcome',
                'my_channel': self.channel_name,
                'user_id': self.user_id,
                'username': self.username,
                'is_host': self.is_host,
                'is_speaker': self.is_speaker,
                'roster': roster_list,
                'viewer_count': viewer_count,
            }))

            # 6. Broadcast user joined to other room participants
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.user_joined',
                        'participant': participant_data,
                        'viewer_count': viewer_count,
                        'sender_channel': self.channel_name,
                    }
                )
        except Exception as e:
            logger.error(f"Error during LiveConsumer.connect: {e}", exc_info=True)

    async def disconnect(self, close_code):
        try:
            # Remove from roster
            group_name = getattr(self, 'room_group_name', None)
            if group_name and group_name in ROOM_ROSTERS:
                ROOM_ROSTERS[group_name].pop(self.channel_name, None)
                roster_list = list(ROOM_ROSTERS[group_name].values())
                viewer_count = len(roster_list)
                if not roster_list:
                    ROOM_ROSTERS.pop(group_name, None)
            else:
                viewer_count = 0

            # Broadcast user left
            if self.channel_layer and group_name:
                await self.channel_layer.group_send(
                    group_name,
                    {
                        'type': 'live.user_left',
                        'channel_name': self.channel_name,
                        'user_id': getattr(self, 'user_id', None),
                        'viewer_count': viewer_count,
                        'is_host': getattr(self, 'is_host', False),
                    }
                )
                await self.channel_layer.group_discard(
                    group_name,
                    self.channel_name
                )
        except Exception as e:
            logger.error(f"Error during LiveConsumer.disconnect: {e}", exc_info=True)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        msg_type = data.get('type')

        # ─── 1. WebRTC Signaling Relay ───
        if msg_type == 'webrtc.signal':
            target_channel = data.get('target_channel')
            signal_data = {
                'type': 'webrtc.signal_relay',
                'signal_type': data.get('signal_type'),  # 'offer', 'answer', 'candidate', 'request_stream'
                'payload': data.get('payload'),
                'sender_channel': self.channel_name,
                'sender_user_id': self.user_id,
                'sender_name': self.full_name,
                'target_channel': target_channel,
            }
            if target_channel and self.channel_layer:
                await self.channel_layer.send(target_channel, signal_data)
            elif self.channel_layer:
                await self.channel_layer.group_send(self.room_group_name, signal_data)

        # ─── 2. Live Chat Message ───
        elif msg_type == 'live.chat':
            text = (data.get('text') or '').strip()
            if not text:
                return

            saved_msg_id = None
            if self.user:
                saved_msg_id = await self._save_live_message(self.user, self.event_id, text, self.is_host, self.is_speaker)

            timestamp = timezone.now().strftime('%H:%M')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_message',
                        'id': saved_msg_id or int(timezone.now().timestamp() * 1000),
                        'user_id': self.user_id,
                        'user': self.full_name,
                        'username': self.username,
                        'avatar': self.avatar_url,
                        'text': text,
                        'is_host': self.is_host,
                        'is_speaker': self.is_speaker,
                        'time': timestamp,
                    }
                )

        # ─── 3. Floating Live Reaction ───
        elif msg_type == 'live.reaction':
            emoji = data.get('emoji', '❤️')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.reaction_broadcast',
                        'id': int(timezone.now().timestamp() * 1000),
                        'emoji': emoji,
                        'sender_id': self.user_id,
                    }
                )

        # ─── 4. Hand Raise (Leve Men) ───
        elif msg_type == 'live.hand_raise':
            raised = bool(data.get('raised', True))
            if self.channel_name in ROOM_ROSTERS.get(self.room_group_name, {}):
                ROOM_ROSTERS[self.room_group_name][self.channel_name]['isHandRaised'] = raised

            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.hand_raise_broadcast',
                        'user_id': self.user_id,
                        'username': self.username,
                        'name': self.full_name,
                        'raised': raised,
                    }
                )

        # ─── 5. Stage Control : Promote Speaker (Host only) ───
        elif msg_type == 'live.promote_speaker':
            if not self.is_host:
                return
            target_id = str(data.get('target_user_id'))
            target_channel = data.get('target_channel')

            # Update in roster
            for ch, p in ROOM_ROSTERS.get(self.room_group_name, {}).items():
                if str(p['id']) == target_id or ch == target_channel:
                    p['isSpeaker'] = True
                    p['isHandRaised'] = False
                    break

            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.speaker_promoted',
                        'target_user_id': target_id,
                        'target_channel': target_channel,
                    }
                )

        # ─── 6. Stage Control : Demote Speaker (Host only) ───
        elif msg_type == 'live.demote_speaker':
            if not self.is_host:
                return
            target_id = str(data.get('target_user_id'))
            for ch, p in ROOM_ROSTERS.get(self.room_group_name, {}).items():
                if str(p['id']) == target_id:
                    p['isSpeaker'] = False
                    break

            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.speaker_demoted',
                        'target_user_id': target_id,
                    }
                )

        # ─── 7. Moderation : Kick Participant (Host only) ───
        elif msg_type == 'live.kick_user':
            if not self.is_host:
                return
            target_id = str(data.get('target_user_id'))
            target_name = data.get('target_name', 'Un participant')

            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.user_kicked',
                        'target_user_id': target_id,
                        'target_name': target_name,
                    }
                )

        # ─── 8. Stream Management : End Live (Host only) ───
        elif msg_type == 'live.end_stream':
            if not self.is_host:
                return
            await self._mark_event_ended(self.event_id)
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.stream_ended',
                    }
                )

    # ─── Channel Layer Handlers ───

    async def live_user_joined(self, event):
        if event.get('sender_channel') != self.channel_name:
            await self.send(text_data=json.dumps({
                'type': 'live.user_joined',
                'participant': event['participant'],
                'viewer_count': event['viewer_count'],
            }))

    async def live_user_left(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.user_left',
            'channel_name': event['channel_name'],
            'user_id': event.get('user_id'),
            'viewer_count': event['viewer_count'],
            'is_host': event.get('is_host', False),
        }))

    async def webrtc_signal_relay(self, event):
        # Do not bounce back to sender
        if event.get('sender_channel') == self.channel_name:
            return
        # If directed to a specific channel, verify it matches
        target = event.get('target_channel')
        if target and target != self.channel_name:
            return

        await self.send(text_data=json.dumps({
            'type': 'webrtc.signal',
            'signal_type': event['signal_type'],
            'payload': event['payload'],
            'sender_channel': event['sender_channel'],
            'sender_user_id': event['sender_user_id'],
            'sender_name': event['sender_name'],
        }))

    async def live_chat_message(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_message',
            'id': event['id'],
            'user_id': event['user_id'],
            'user': event['user'],
            'username': event['username'],
            'avatar': event['avatar'],
            'text': event['text'],
            'is_host': event['is_host'],
            'is_speaker': event['is_speaker'],
            'time': event['time'],
        }))

    async def live_reaction_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.reaction',
            'id': event['id'],
            'emoji': event['emoji'],
            'sender_id': event['sender_id'],
        }))

    async def live_hand_raise_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.hand_raise',
            'user_id': event['user_id'],
            'username': event['username'],
            'name': event['name'],
            'raised': event['raised'],
        }))

    async def live_speaker_promoted(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.speaker_promoted',
            'target_user_id': event['target_user_id'],
            'target_channel': event.get('target_channel'),
        }))

    async def live_speaker_demoted(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.speaker_demoted',
            'target_user_id': event['target_user_id'],
        }))

    async def live_user_kicked(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.user_kicked',
            'target_user_id': event['target_user_id'],
            'target_name': event['target_name'],
        }))

    async def live_stream_ended(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.stream_ended',
        }))

    # ─── Database Helpers ───

    def _get_token_from_scope(self):
        query_string = self.scope.get('query_string', b'').decode('utf-8')
        params = dict(param.split('=', 1) for param in query_string.split('&') if '=' in param)
        return params.get('token')

    @database_sync_to_async
    def _get_user_from_token(self, token_str):
        try:
            token = AccessToken(token_str)
            user_id = token['user_id']
            return User.objects.get(id=user_id)
        except (InvalidToken, TokenError, User.DoesNotExist, KeyError):
            return None

    @database_sync_to_async
    def _get_user_avatar(self, user):
        try:
            if hasattr(user, 'profil') and user.profil.photo:
                return user.profil.photo.url
        except Exception:
            pass
        return None

    @database_sync_to_async
    def _is_host(self, user, event_id):
        if not user:
            return False
        if user.is_staff:
            return True
        from .models import Evenement
        try:
            # Match numeric ID or room_name
            if event_id.isdigit():
                event = Evenement.objects.filter(id=int(event_id)).first()
            else:
                clean_id = event_id.replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
                else:
                    event = Evenement.objects.filter(live_room_name=event_id).first()
            if event and event.owner_id == user.id:
                return True
        except Exception:
            pass
        return False

    @database_sync_to_async
    def _save_live_message(self, user, event_id, text, is_host, is_speaker):
        from .models import Evenement, LiveMessage
        try:
            event = None
            if event_id.isdigit():
                event = Evenement.objects.filter(id=int(event_id)).first()
            else:
                clean_id = event_id.replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
            if event:
                msg = LiveMessage.objects.create(
                    evenement=event,
                    user=user,
                    text=text,
                    is_host=is_host,
                    is_speaker=is_speaker
                )
                return msg.id
        except Exception as e:
            logger.error(f"Error saving live message: {e}")
        return None

    @database_sync_to_async
    def _mark_event_ended(self, event_id):
        from .models import Evenement
        try:
            event = None
            if event_id.isdigit():
                event = Evenement.objects.filter(id=int(event_id)).first()
            else:
                clean_id = event_id.replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
            if event:
                event.is_live = False
                event.status = 'termine'
                event.actual_ended_at = timezone.now()
                event.save()
        except Exception as e:
            logger.error(f"Error ending event: {e}")
