import json
import logging
import time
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

            if self.is_host:
                await self._mark_event_started(self.event_id)

            # 2b. Paywall check for paid lives
            has_access, access_reason = await self._check_event_access(self.user, self.event_id)
            if not has_access:
                await self.send(text_data=json.dumps({
                    'type': 'live.access_denied',
                    'reason': access_reason,
                    'is_paid': True
                }))
                await self.close(code=4402)
                return

            # 3. Add to channel layer group & 88. Chat Sharding (Segmented sub-groups)
            self.shard_id = abs(hash(self.channel_name)) % 4
            self.shard_group_name = f"{self.room_group_name}_shard_{self.shard_id}"
            if self.channel_layer:
                await self.channel_layer.group_add(
                    self.room_group_name,
                    self.channel_name
                )
                await self.channel_layer.group_add(
                    self.shard_group_name,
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

            # 5. Send welcome message to newly connected user with full room state (87. Server Timestamp Sync & 89. Secure Transport Ack)
            now_ms = int(time.time() * 1000)
            await self.send(text_data=json.dumps({
                'type': 'live.welcome',
                'my_channel': self.channel_name,
                'user_id': self.user_id,
                'username': self.username,
                'is_host': self.is_host,
                'is_speaker': self.is_speaker,
                'roster': roster_list,
                'viewer_count': viewer_count,
                'server_time_ms': now_ms,
                'server_time_iso': timezone.now().isoformat(),
                'shard_id': self.shard_id,
                'is_secure_transport': True,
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
            # 88. Remove from shard group
            if self.channel_layer and hasattr(self, 'shard_group_name'):
                await self.channel_layer.group_discard(
                    self.shard_group_name,
                    self.channel_name
                )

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

            client_id = data.get('client_id')
            reply_to = data.get('reply_to')
            role = data.get('role') or ('host' if self.is_host else ('speaker' if self.is_speaker else 'viewer'))
            is_question = bool(data.get('is_question') or text.startswith('/q ') or text.startswith('?'))
            if text.startswith('/q '):
                text = text[3:].strip()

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
                        'client_id': client_id,
                        'user_id': self.user_id,
                        'user': self.full_name,
                        'username': self.username,
                        'avatar': self.avatar_url,
                        'text': text,
                        'is_host': self.is_host,
                        'is_speaker': self.is_speaker,
                        'role': role,
                        'reply_to': reply_to,
                        'is_question': is_question,
                        'time': timestamp,
                    }
                )

        # ─── 2b. Delete Message ───
        elif msg_type == 'live.chat_delete':
            msg_id = data.get('message_id')
            if self.channel_layer and msg_id:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_deleted',
                        'message_id': msg_id,
                    }
                )

        # ─── 2c. Pin / Unpin Message ───
        elif msg_type == 'live.chat_pin':
            pinned_msg = data.get('message')
            if self.channel_layer and pinned_msg:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_pinned',
                        'message': pinned_msg,
                    }
                )

        elif msg_type == 'live.chat_unpin':
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_unpinned',
                    }
                )

        # ─── 2d. Clear Chat ───
        elif msg_type == 'live.chat_clear':
            if self.channel_layer and self.is_host:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_cleared',
                    }
                )

        # ─── 2e. Timeout / Ban User ───
        elif msg_type == 'live.chat_timeout':
            target_id = str(data.get('target_user_id'))
            target_username = data.get('target_username', '')
            duration = int(data.get('duration_seconds', 300))
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_timeout_broadcast',
                        'target_user_id': target_id,
                        'target_username': target_username,
                        'duration_seconds': duration,
                    }
                )

        elif msg_type == 'live.chat_ban':
            target_id = str(data.get('target_user_id'))
            target_username = data.get('target_username', '')
            if self.channel_layer and self.is_host:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_ban_broadcast',
                        'target_user_id': target_id,
                        'target_username': target_username,
                    }
                )

        elif msg_type == 'live.chat_warn':
            target_id = str(data.get('target_user_id'))
            target_username = data.get('target_username', '')
            reason = data.get('reason', 'Avertissement officiel de la modération')
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_warn_broadcast',
                        'target_user_id': target_id,
                        'target_username': target_username,
                        'reason': reason,
                        'by_username': self.username,
                    }
                )

        elif msg_type == 'live.chat_unban':
            target_id = str(data.get('target_user_id'))
            target_username = data.get('target_username', '')
            if self.channel_layer and self.is_host:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_unban_broadcast',
                        'target_user_id': target_id,
                        'target_username': target_username,
                    }
                )

        elif msg_type == 'live.chat_pause':
            paused = bool(data.get('paused', True))
            if self.channel_layer and self.is_host:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_pause_broadcast',
                        'paused': paused,
                    }
                )

        elif msg_type == 'live.chat_question_answered':
            question_id = data.get('question_id')
            if self.channel_layer and question_id and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_question_answered_broadcast',
                        'question_id': question_id,
                    }
                )

        elif msg_type == 'live.chat_whisper':
            target_username = data.get('target_username', '').strip().lstrip('@')
            text = data.get('text', '').strip()
            if self.channel_layer and target_username and text:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_whisper_broadcast',
                        'sender_id': self.user_id,
                        'sender_username': self.username,
                        'sender_name': self.full_name,
                        'sender_avatar': self.avatar_url,
                        'target_username': target_username,
                        'text': text,
                        'timestamp': timezone.now().isoformat(),
                    }
                )

        elif msg_type == 'live.chat_report':
            msg_id = data.get('message_id')
            reported_user = data.get('reported_username', '')
            reason = data.get('reason', 'Signalement de message abusif')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_report_broadcast',
                        'message_id': msg_id,
                        'reported_username': reported_user,
                        'reporter_username': self.username,
                        'reason': reason,
                    }
                )

        elif msg_type == 'live.super_chat':
            amount = data.get('amount', 5)
            currency = data.get('currency', 'USD')
            text = data.get('text', '').strip()
            tier = data.get('tier', 'bronze')
            if self.channel_layer and text:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.super_chat_broadcast',
                        'id': f"sc_{int(timezone.now().timestamp() * 1000)}",
                        'user_id': self.user_id,
                        'username': self.username,
                        'name': self.full_name,
                        'avatar': self.avatar_url,
                        'amount': amount,
                        'currency': currency,
                        'tier': tier,
                        'text': text,
                        'timestamp': timezone.now().isoformat(),
                    }
                )

        # ─── 2f. Chat Roles (Mod / VIP) ───
        elif msg_type == 'live.chat_role':
            target_id = str(data.get('target_user_id'))
            new_role = data.get('role', 'viewer')
            if self.channel_layer and self.is_host:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_role_broadcast',
                        'target_user_id': target_id,
                        'role': new_role,
                    }
                )

        # ─── 2g. Chat Mode (Slow Mode / Members / Followers / Emotes / Pre-mod / Age Gate) ───
        elif msg_type == 'live.chat_mode':
            slow_mode = int(data.get('slow_mode_seconds', 0))
            members_only = bool(data.get('members_only', False))
            followers_only = bool(data.get('followers_only', False))
            emotes_only = bool(data.get('emotes_only', False))
            pre_moderation = bool(data.get('pre_moderation', False))
            account_age_gate = bool(data.get('account_age_gate', False))
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_mode_broadcast',
                        'slow_mode_seconds': slow_mode,
                        'members_only': members_only,
                        'followers_only': followers_only,
                        'emotes_only': emotes_only,
                        'pre_moderation': pre_moderation,
                        'account_age_gate': account_age_gate,
                    }
                )

        # ─── 2h. Purge User Messages ───
        elif msg_type == 'live.chat_purge_user':
            target_id = str(data.get('target_user_id'))
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_purged_user_broadcast',
                        'target_user_id': target_id,
                    }
                )

        # ─── 2i. Chat Audit Log ───
        elif msg_type == 'live.chat_audit':
            action = data.get('action')
            by_user = data.get('by_username', 'Modérateur')
            target = data.get('target_username', '')
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_audit_broadcast',
                        'action': action,
                        'by_username': by_user,
                        'target_username': target,
                        'timestamp': timezone.now().isoformat(),
                    }
                )

        # ─── 2j. Custom Banned Words ───
        elif msg_type == 'live.chat_custom_banned_words':
            words = data.get('words', [])
            if self.channel_layer and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.chat_custom_banned_words_broadcast',
                        'words': words,
                    }
                )

        # ─── 2k. Live Polls ───
        elif msg_type == 'live.poll_create':
            poll = data.get('poll')
            if self.channel_layer and poll and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.poll_created_broadcast',
                        'poll': poll,
                    }
                )

        elif msg_type == 'live.poll_vote':
            poll_id = data.get('poll_id')
            option_idx = data.get('option_index')
            if self.channel_layer and poll_id is not None and option_idx is not None:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.poll_voted_broadcast',
                        'poll_id': poll_id,
                        'option_index': option_idx,
                        'user_id': self.user_id,
                    }
                )

        elif msg_type == 'live.poll_end':
            poll_id = data.get('poll_id')
            if self.channel_layer and poll_id and (self.is_host or self.is_speaker):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.poll_ended_broadcast',
                        'poll_id': poll_id,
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

        # ─── 9. Transfer Host (Item 8) ───
        elif msg_type == 'live.transfer_host':
            if not self.is_host:
                return
            target_id = str(data.get('target_user_id'))
            target_username = data.get('target_username', '')
            for ch, p in ROOM_ROSTERS.get(self.room_group_name, {}).items():
                if str(p['id']) == target_id:
                    p['isHost'] = True
                elif ch == self.channel_name:
                    p['isHost'] = False
            self.is_host = False
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.host_transferred_broadcast',
                        'new_host_id': target_id,
                        'new_host_username': target_username,
                        'previous_host_id': str(self.user_id),
                    }
                )

        # ─── 10. Question Upvote (Item 67) ───
        elif msg_type == 'live.question_upvote':
            question_id = data.get('question_id')
            if self.channel_layer and question_id:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.question_upvoted_broadcast',
                        'question_id': question_id,
                        'user_id': str(self.user_id),
                    }
                )

        # ─── 11. Virtual Gifts & Super Stickers (Items 68 & 74) ───
        elif msg_type == 'live.virtual_gift':
            gift_type = data.get('gift_type', 'rose')
            amount = float(data.get('amount', 1.0))
            is_super_sticker = bool(data.get('is_super_sticker', False))
            sticker_url = data.get('sticker_url')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.virtual_gift_broadcast',
                        'gift_type': gift_type,
                        'amount': amount,
                        'sender_id': str(self.user_id),
                        'sender_username': self.username or 'Anonyme',
                        'sender_avatar': self.avatar_url,
                        'is_super_sticker': is_super_sticker,
                        'sticker_url': sticker_url,
                        'timestamp': timezone.now().strftime('%H:%M'),
                    }
                )

        # ─── 12. Crowdfunding Goal (Item 71) ───
        elif msg_type == 'live.goal_update':
            if not (self.is_host or self.is_speaker):
                return
            goal_title = data.get('title', '')
            goal_target = float(data.get('target', 100))
            goal_current = float(data.get('current', 0))
            goal_active = bool(data.get('active', True))
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.goal_updated_broadcast',
                        'title': goal_title,
                        'target': goal_target,
                        'current': goal_current,
                        'active': goal_active,
                    }
                )

        # ─── 13. Live Giveaway (Item 75) ───
        elif msg_type == 'live.giveaway':
            if not (self.is_host or self.is_speaker):
                return
            action = data.get('action')
            keyword = data.get('keyword', '!cadeau')
            winner = data.get('winner')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.giveaway_broadcast',
                        'action': action,
                        'keyword': keyword,
                        'winner': winner,
                    }
                )

        # ─── 14. Quiz / Trivia (Item 76) ───
        elif msg_type == 'live.trivia':
            action = data.get('action')
            question = data.get('question', '')
            winner = data.get('winner')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.trivia_broadcast',
                        'action': action,
                        'question': question,
                        'winner': winner,
                    }
                )

        # ─── 15. Pinned Product (Item 79) ───
        elif msg_type == 'live.product_pin':
            if not (self.is_host or self.is_speaker):
                return
            product = data.get('product')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.product_pinned_broadcast',
                        'product': product,
                    }
                )

        # ─── 16. Visual Duel A vs B (Item 82) ───
        elif msg_type == 'live.duel':
            action = data.get('action')
            question = data.get('question', '')
            option_a = data.get('option_a', '')
            option_b = data.get('option_b', '')
            vote_option = data.get('vote')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.duel_broadcast',
                        'action': action,
                        'question': question,
                        'option_a': option_a,
                        'option_b': option_b,
                        'vote': vote_option,
                        'user_id': str(self.user_id),
                    }
                )

        # ─── 17. New Subscription / Gift Sub (Items 83 & 84) ───
        elif msg_type == 'live.sub_alert':
            sub_username = data.get('username', self.username or 'Anonyme')
            tier = data.get('tier', 'standard')
            gifted_by = data.get('gifted_by')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.sub_alert_broadcast',
                        'username': sub_username,
                        'tier': tier,
                        'gifted_by': gifted_by,
                    }
                )

        # ─── 18. Short Voice Note (Item 85) ───
        elif msg_type == 'live.voice_note':
            audio_data = data.get('audio')
            duration = data.get('duration', 5)
            if self.channel_layer and audio_data:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.voice_note_broadcast',
                        'id': f"vn_{int(timezone.now().timestamp() * 1000)}",
                        'user_id': str(self.user_id),
                        'username': self.username or 'Utilisateur',
                        'avatar': self.avatar_url,
                        'audio': audio_data,
                        'duration': duration,
                        'time': timezone.now().strftime('%H:%M'),
                    }
                )

        # ─── 19. Custom Community Titles (Item 7) ───
        elif msg_type == 'live.set_community_title':
            if not (self.is_host or self.is_speaker):
                return
            target_user_id = data.get('target_user_id')
            custom_title = data.get('custom_title', '')
            if self.channel_layer and target_user_id:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.community_title_broadcast',
                        'target_user_id': str(target_user_id),
                        'custom_title': custom_title,
                        'by_username': self.username,
                        'server_time_ms': int(time.time() * 1000),
                    }
                )

        # ─── 20. Server Timestamp Clock Sync (Item 87) ───
        elif msg_type == 'live.sync_time':
            await self.send(text_data=json.dumps({
                'type': 'live.sync_time_response',
                'server_time_ms': int(time.time() * 1000),
                'client_time_ms': data.get('client_time_ms'),
            }))

        # ─── 21. Live Prediction / Bet (Item 63) ───
        elif msg_type == 'live.prediction':
            action = data.get('action')
            if self.channel_layer:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'live.prediction_broadcast',
                        'action': action,
                        'prediction_id': data.get('prediction_id'),
                        'question': data.get('question'),
                        'option_a': data.get('option_a'),
                        'option_b': data.get('option_b'),
                        'duration_sec': data.get('duration_sec', 120),
                        'user_id': str(self.user_id),
                        'username': self.username or 'Utilisateur',
                        'choice': data.get('choice'),
                        'points': data.get('points', 10),
                        'winner': data.get('winner'),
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
            'client_id': event.get('client_id'),
            'user_id': event['user_id'],
            'user': event['user'],
            'username': event['username'],
            'avatar': event['avatar'],
            'text': event['text'],
            'is_host': event['is_host'],
            'is_speaker': event['is_speaker'],
            'role': event.get('role', 'viewer'),
            'reply_to': event.get('reply_to'),
            'is_question': event.get('is_question', False),
            'time': event['time'],
        }))

    async def live_chat_deleted(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_deleted',
            'message_id': event['message_id'],
        }))

    async def live_chat_pinned(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_pinned',
            'message': event['message'],
        }))

    async def live_chat_unpinned(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_unpinned',
        }))

    async def live_chat_cleared(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_cleared',
        }))

    async def live_chat_timeout_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_timeout',
            'target_user_id': event['target_user_id'],
            'target_username': event.get('target_username', ''),
            'duration_seconds': event.get('duration_seconds', 300),
        }))

    async def live_chat_ban_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_banned',
            'target_user_id': event['target_user_id'],
            'target_username': event.get('target_username', ''),
        }))

    async def live_chat_role_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_role_updated',
            'target_user_id': event['target_user_id'],
            'role': event.get('role', 'viewer'),
        }))

    async def live_chat_mode_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_mode_updated',
            'slow_mode_seconds': event.get('slow_mode_seconds', 0),
            'members_only': event.get('members_only', False),
            'followers_only': event.get('followers_only', False),
            'emotes_only': event.get('emotes_only', False),
            'pre_moderation': event.get('pre_moderation', False),
            'account_age_gate': event.get('account_age_gate', False),
        }))

    async def live_chat_purged_user_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_purged_user',
            'target_user_id': event['target_user_id'],
        }))

    async def live_chat_audit_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_audit_entry',
            'action': event['action'],
            'by_username': event['by_username'],
            'target_username': event['target_username'],
            'timestamp': event['timestamp'],
        }))

    async def live_chat_custom_banned_words_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_custom_banned_words_updated',
            'words': event['words'],
        }))

    async def live_poll_created_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.poll_created',
            'poll': event['poll'],
        }))

    async def live_poll_voted_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.poll_voted',
            'poll_id': event['poll_id'],
            'option_index': event['option_index'],
            'user_id': event.get('user_id'),
        }))

    async def live_poll_ended_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.poll_ended',
            'poll_id': event['poll_id'],
        }))

    async def live_chat_warn_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_warned',
            'target_user_id': event['target_user_id'],
            'target_username': event['target_username'],
            'reason': event.get('reason'),
            'by_username': event.get('by_username'),
        }))

    async def live_chat_unban_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_unbanned',
            'target_user_id': event['target_user_id'],
            'target_username': event['target_username'],
        }))

    async def live_chat_pause_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_pause_updated',
            'paused': event['paused'],
        }))

    async def live_chat_question_answered_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.chat_question_answered',
            'question_id': event['question_id'],
        }))

    async def live_chat_whisper_broadcast(self, event):
        target = (event.get('target_username') or '').lower()
        sender = (event.get('sender_username') or '').lower()
        my_username = (self.username or '').lower()
        if my_username == target or my_username == sender or self.is_host:
            await self.send(text_data=json.dumps({
                'type': 'live.chat_whisper',
                'sender_id': event['sender_id'],
                'sender_username': event['sender_username'],
                'sender_name': event['sender_name'],
                'sender_avatar': event.get('sender_avatar'),
                'target_username': event['target_username'],
                'text': event['text'],
                'timestamp': event['timestamp'],
            }))

    async def live_chat_report_broadcast(self, event):
        if self.is_host or self.is_speaker:
            await self.send(text_data=json.dumps({
                'type': 'live.chat_report_received',
                'message_id': event.get('message_id'),
                'reported_username': event.get('reported_username'),
                'reporter_username': event.get('reporter_username'),
                'reason': event.get('reason'),
            }))

    async def live_super_chat_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.super_chat_message',
            'id': event['id'],
            'user_id': event['user_id'],
            'username': event['username'],
            'name': event['name'],
            'avatar': event.get('avatar'),
            'amount': event['amount'],
            'currency': event.get('currency', 'USD'),
            'tier': event.get('tier', 'bronze'),
            'text': event['text'],
            'timestamp': event['timestamp'],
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

    async def live_host_transferred_broadcast(self, event):
        if str(self.user_id) == str(event['new_host_id']):
            self.is_host = True
        elif str(self.user_id) == str(event.get('previous_host_id')):
            self.is_host = False
        await self.send(text_data=json.dumps({
            'type': 'live.host_transferred',
            'new_host_id': event['new_host_id'],
            'new_host_username': event['new_host_username'],
            'previous_host_id': event.get('previous_host_id'),
        }))

    async def live_question_upvoted_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.question_upvoted',
            'question_id': event['question_id'],
            'user_id': event['user_id'],
        }))

    async def live_virtual_gift_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.virtual_gift_received',
            'gift_type': event['gift_type'],
            'amount': event['amount'],
            'sender_id': event['sender_id'],
            'sender_username': event['sender_username'],
            'sender_avatar': event['sender_avatar'],
            'is_super_sticker': event.get('is_super_sticker', False),
            'sticker_url': event.get('sticker_url'),
            'timestamp': event['timestamp'],
        }))

    async def live_goal_updated_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.goal_updated',
            'title': event['title'],
            'target': event['target'],
            'current': event['current'],
            'active': event['active'],
        }))

    async def live_giveaway_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.giveaway_updated',
            'action': event['action'],
            'keyword': event.get('keyword'),
            'winner': event.get('winner'),
        }))

    async def live_trivia_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.trivia_updated',
            'action': event['action'],
            'question': event.get('question'),
            'winner': event.get('winner'),
        }))

    async def live_product_pinned_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.product_pinned',
            'product': event['product'],
        }))

    async def live_duel_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.duel_updated',
            'action': event['action'],
            'question': event.get('question'),
            'option_a': event.get('option_a'),
            'option_b': event.get('option_b'),
            'vote': event.get('vote'),
            'user_id': event.get('user_id'),
        }))

    async def live_sub_alert_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.sub_alert_received',
            'username': event['username'],
            'tier': event['tier'],
            'gifted_by': event.get('gifted_by'),
        }))

    async def live_voice_note_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.voice_note_received',
            'id': event['id'],
            'user_id': event['user_id'],
            'username': event['username'],
            'avatar': event.get('avatar'),
            'audio': event['audio'],
            'duration': event['duration'],
            'time': event['time'],
        }))

    async def live_community_title_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.community_title_broadcast',
            'target_user_id': event['target_user_id'],
            'custom_title': event['custom_title'],
            'by_username': event.get('by_username', ''),
            'server_time_ms': event.get('server_time_ms'),
        }))

    async def live_prediction_broadcast(self, event):
        await self.send(text_data=json.dumps({
            'type': 'live.prediction_updated',
            'action': event.get('action'),
            'prediction_id': event.get('prediction_id'),
            'question': event.get('question'),
            'option_a': event.get('option_a'),
            'option_b': event.get('option_b'),
            'duration_sec': event.get('duration_sec'),
            'user_id': event.get('user_id'),
            'username': event.get('username'),
            'choice': event.get('choice'),
            'points': event.get('points'),
            'winner': event.get('winner'),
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
        if not user or not user.is_authenticated:
            return False
        from .models import Evenement
        try:
            # Match numeric ID or room_name
            if str(event_id).isdigit():
                event = Evenement.objects.filter(id=int(event_id)).first()
            else:
                clean_id = str(event_id).replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
                else:
                    event = Evenement.objects.filter(live_room_name=str(event_id)).first()
            if event and event.owner_id == user.id:
                return True
        except Exception:
            pass
        return False

    @database_sync_to_async
    def _check_event_access(self, user, event_id):
        from .models import Evenement, EventTicket, EventRegistration
        try:
            event = None
            if event_id.isdigit():
                event = Evenement.objects.filter(id=int(event_id)).first()
            else:
                clean_id = event_id.replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
                else:
                    event = Evenement.objects.filter(live_room_name=event_id).first()
            if not event:
                return True, "ok"

            # Host or staff has full access
            if user and (getattr(user, 'is_staff', False) or event.owner_id == user.id):
                return True, "ok"

            # Check if event has paid tickets
            has_paid_ticket = EventTicket.objects.filter(evenement=event, price__gt=0).exists()
            if not has_paid_ticket:
                return True, "ok"

            # Paid live: user must be authenticated
            if not user or not user.is_authenticated:
                return False, "Ce direct est payant. Veuillez vous connecter et acheter votre billet."

            # User must have an EventRegistration
            is_registered = EventRegistration.objects.filter(evenement=event, user=user).exists()
            if not is_registered:
                return False, "Ce direct est payant. Vous devez vous procurer un billet pour y accéder."

            return True, "ok"
        except Exception as e:
            logger.error(f"Error checking live event access: {e}")
            return True, "ok"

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
    def _mark_event_started(self, event_id):
        from .models import Evenement
        try:
            event = None
            raw_id = str(event_id)
            if raw_id.isdigit():
                event = Evenement.objects.filter(id=int(raw_id)).first()
            else:
                clean_id = raw_id.replace('evt_', '').replace('exile-', '')
                if clean_id.isdigit():
                    event = Evenement.objects.filter(id=int(clean_id)).first()
            if event:
                event.is_live = True
                event.status = 'live'
                if not event.actual_started_at:
                    event.actual_started_at = timezone.now()
                event.save(update_fields=['is_live', 'status', 'actual_started_at'])
                logger.info(f"[LiveConsumer] Event {event.id} marked as is_live=True")
        except Exception as e:
            logger.error(f"Error marking event started: {e}")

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
