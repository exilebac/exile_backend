import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

User = get_user_model()


class ChatConsumer(AsyncWebsocketConsumer):
    """
    WebSocket Consumer for real-time messaging.
    Auth: JWT via ?token= query param
    Security: Only ACCEPTED demandes allow connection.
    """

    async def connect(self):
        self.conversation_id = self.scope['url_route']['kwargs']['conversation_id']
        self.room_group_name = f'chat_{self.conversation_id}'

        # Accept connection first to avoid ASGI 500 Handshake errors
        await self.accept()

        # 1. Authenticate via JWT query param
        token_str = self._get_token_from_scope()
        if not token_str:
            await self.close(code=4001)  # Unauthorized
            return

        user = await self._get_user_from_token(token_str)
        if not user:
            await self.close(code=4001)
            return

        self.user = user

        # 2. Verify user is a conversation participant
        is_participant = await self._is_participant(user, self.conversation_id)
        if not is_participant:
            await self.close(code=4003)  # Forbidden
            return

        # 3. Join the channel group if channel_layer exists
        if self.channel_layer:
            try:
                await self.channel_layer.group_add(
                    self.room_group_name,
                    self.channel_name
                )

                # 4. Broadcast presence: user is online
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'user.presence',
                        'user_id': str(user.id),
                        'username': user.username,
                        'status': 'online',
                    }
                )
                from API.vault_consumers import register_user_online, ONLINE_USER_UUIDS
                register_user_online(str(user.id))

                # Automatically mark received messages as read on connect and broadcast to sender
                await self._mark_messages_read()
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'chat.read',
                        'user_id': str(user.id),
                        'conversation_id': str(self.conversation_id),
                    }
                )

                # 5. Send current status of all other participants directly to this newly connected user
                other_participants = await self._get_other_participants(self.conversation_id, user)
                for op in other_participants:
                    op_id = str(op['id'])
                    is_on = await self._is_user_online_db(op_id, op.get('uuid'))
                    await self.send(text_data=json.dumps({
                        'type': 'user.presence',
                        'user_id': op_id,
                        'username': op.get('username', ''),
                        'status': 'online' if is_on else 'offline',
                    }))
            except Exception:
                pass

    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            # Broadcast offline presence
            if hasattr(self, 'user'):
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'user.presence',
                        'user_id': str(self.user.id),
                        'username': self.user.username,
                        'status': 'offline',
                    }
                )
                from API.vault_consumers import unregister_user_offline
                unregister_user_offline(str(self.user.id))
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive(self, text_data):
        """Handle messages received from WebSocket client."""
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        msg_type = data.get('type')

        if msg_type == 'chat.message':
            await self._handle_chat_message(data)
        elif msg_type == 'chat.typing':
            await self._handle_typing(data)
        elif msg_type == 'chat.read':
            await self._handle_read(data)
        elif msg_type == 'chat.edit':
            await self._handle_edit(data)
        elif msg_type == 'chat.delete':
            await self._handle_delete(data)
        elif msg_type in ('chat.query_presence', 'user.query_presence', 'chat.ping'):
            await self._handle_query_presence()

    async def _handle_query_presence(self):
        try:
            other_participants = await self._get_other_participants(self.conversation_id, self.user)
            for op in other_participants:
                op_id = str(op['id'])
                is_on = await self._is_user_online_db(op_id, op.get('uuid'))
                await self.send(text_data=json.dumps({
                    'type': 'user.presence',
                    'user_id': op_id,
                    'username': op.get('username', ''),
                    'status': 'online' if is_on else 'offline',
                }))
        except Exception:
            pass

    # ──────────────────────────────────────────────
    # Handlers — save to DB then broadcast to group
    # ──────────────────────────────────────────────

    async def _handle_chat_message(self, data):
        content = data.get('content', '').strip()
        reply_to_id = data.get('reply_to_id')
        message_id = data.get('message_id') or data.get('id')
        if not content and not message_id:
            return

        message = await self._save_message(
            content=content,
            reply_to_id=reply_to_id,
            message_id=message_id,
        )
        if not message:
            return

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat.message',
                'id': str(message['id']),
                'message_id': str(message['id']),
                'conversation': int(self.conversation_id),
                'conversation_id': str(self.conversation_id),
                'content': message['content'],
                'sender': {
                    'id': self.user.id,
                    'username': self.user.username,
                    'full_name': self.user.get_full_name() or self.user.username,
                    'avatar_url': message.get('sender_avatar', ''),
                },
                'sender_id': str(self.user.id),
                'sender_name': self.user.get_full_name() or self.user.username,
                'sender_username': self.user.username,
                'sender_avatar': message.get('sender_avatar', ''),
                'created_at': message['created_at'],
                'read': False,
                'is_important': False,
                'reply_to_id': message.get('reply_to_id') or reply_to_id,
                'reply_preview': message.get('reply_preview'),
            }
        )

    async def _handle_typing(self, data):
        is_typing = data.get('is_typing', False)
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat.typing',
                'user_id': str(self.user.id),
                'username': self.user.get_full_name() or self.user.username,
                'is_typing': is_typing,
            }
        )

    async def _handle_read(self, data):
        await self._mark_messages_read()
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat.read',
                'user_id': str(self.user.id),
                'conversation_id': str(self.conversation_id),
            }
        )

    async def _handle_edit(self, data):
        message_id = data.get('message_id')
        new_content = data.get('content', '').strip()
        if not message_id or not new_content:
            return

        success = await self._edit_message(message_id, new_content)
        if success:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'chat.edit',
                    'message_id': str(message_id),
                    'content': new_content,
                    'editor_id': str(self.user.id),
                }
            )

    async def _handle_delete(self, data):
        message_id = data.get('message_id')
        delete_for_all = data.get('delete_for_all', False)
        if not message_id:
            return

        success = await self._delete_message(message_id, delete_for_all)
        if success:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'chat.delete',
                    'message_id': str(message_id),
                    'delete_for_all': delete_for_all,
                    'deleter_id': str(self.user.id),
                }
            )

    # ──────────────────────────────────────────────
    # Group event handlers — send to WebSocket client
    # ──────────────────────────────────────────────

    async def chat_message(self, event):
        await self.send(text_data=json.dumps({
            'type': 'chat.message',
            **event
        }))

    async def chat_typing(self, event):
        # Don't send typing indicator back to the person who is typing
        if str(event.get('user_id')) != str(self.user.id):
            await self.send(text_data=json.dumps({
                'type': 'chat.typing',
                **event
            }))

    async def chat_read(self, event):
        await self.send(text_data=json.dumps({
            'type': 'chat.read',
            **event
        }))

    async def chat_edit(self, event):
        await self.send(text_data=json.dumps({
            'type': 'chat.edit',
            **event
        }))

    async def chat_delete(self, event):
        await self.send(text_data=json.dumps({
            'type': 'chat.delete',
            **event
        }))

    async def user_presence(self, event):
        # Don't echo own presence back
        if str(event.get('user_id')) != str(self.user.id):
            await self.send(text_data=json.dumps({
                'type': 'user.presence',
                **event
            }))

    async def chat_request_accepted(self, event):
        """Notify sender that their connection request was accepted."""
        await self.send(text_data=json.dumps({
            'type': 'chat.request_accepted',
            **event
        }))

    # ──────────────────────────────────────────────
    # DB helpers
    # ──────────────────────────────────────────────

    def _get_token_from_scope(self):
        query_string = self.scope.get('query_string', b'').decode('utf-8')
        params = dict(param.split('=') for param in query_string.split('&') if '=' in param)
        token = params.get('token')
        if token:
            import urllib.parse
            token = urllib.parse.unquote(token).strip()
            if token.lower().startswith('bearer '):
                token = token[7:].strip()
            return token.strip('\'"')
        return None

    @database_sync_to_async
    def _get_user_from_token(self, token_str):
        try:
            token = AccessToken(token_str)
            user_id = token['user_id']
            return User.objects.get(id=user_id, is_active=True)
        except (InvalidToken, TokenError, User.DoesNotExist, KeyError):
            return None

    @database_sync_to_async
    def _is_participant(self, user, conversation_id):
        from conversations.models import Conversation
        return Conversation.objects.filter(
            id=conversation_id,
            participants=user
        ).exists()

    @database_sync_to_async
    def _get_other_participants(self, conversation_id, current_user):
        from conversations.models import Conversation
        try:
            conv = Conversation.objects.prefetch_related('participants').get(id=conversation_id)
            return [
                {
                    'id': p.id,
                    'uuid': str(getattr(p, 'uuid', p.id)),
                    'username': p.username
                }
                for p in conv.participants.exclude(id=current_user.id)
            ]
        except Exception:
            return []

    @database_sync_to_async
    def _is_user_online_db(self, user_id, user_uuid=None):
        try:
            from API.views import get_all_online_user_ids
            from API.vault_consumers import ONLINE_USER_UUIDS
            all_online = get_all_online_user_ids()
            if int(user_id) in all_online:
                return True
            clean_uuid = str(user_uuid or '')
            return (str(user_id) in ONLINE_USER_UUIDS) or (bool(clean_uuid) and clean_uuid in ONLINE_USER_UUIDS)
        except Exception:
            return False

    @database_sync_to_async
    def _save_message(self, content, reply_to_id=None, message_id=None):
        from conversations.models import Conversation, Message
        from conversations.serializers import get_user_avatar_url
        try:
            conversation = Conversation.objects.get(id=self.conversation_id)

            # Check if participants are blocked
            from blocked.models import BlockedUser
            from django.db.models import Q
            other_participants = conversation.participants.exclude(id=self.user.id)
            if BlockedUser.objects.filter(
                Q(blocker=self.user, blocked__in=other_participants) |
                Q(blocker__in=other_participants, blocked=self.user)
            ).exists():
                print(f"[WebSocket] Blocked relation exists in conv {self.conversation_id}, refusing message.")
                return None

            if message_id:
                existing = Message.objects.filter(id=message_id, conversation=conversation).first()
                if existing:
                    reply_preview_data = None
                    if existing.reply_to:
                        reply_preview_data = {
                            'sender_name': existing.reply_to.sender.full_name or existing.reply_to.sender.username,
                            'content': existing.reply_to.content
                        }
                    return {
                        'id': existing.id,
                        'content': existing.content,
                        'created_at': existing.created_at.isoformat(),
                        'sender_avatar': get_user_avatar_url(self.user) or '',
                        'reply_to_id': str(existing.reply_to.id) if existing.reply_to else None,
                        'reply_preview': reply_preview_data,
                    }

            reply_to_msg = None
            if reply_to_id:
                try:
                    reply_to_msg = Message.objects.filter(id=reply_to_id, conversation=conversation).first()
                except Exception:
                    pass

            msg = Message.objects.create(
                conversation=conversation,
                sender=self.user,
                content=content,
                reply_to=reply_to_msg,
            )
            # Update conversation timestamp
            conversation.save()

            reply_preview_data = None
            if reply_to_msg:
                reply_preview_data = {
                    'sender_name': reply_to_msg.sender.full_name or reply_to_msg.sender.username,
                    'content': reply_to_msg.content
                }

            return {
                'id': msg.id,
                'content': msg.content,
                'created_at': msg.created_at.isoformat(),
                'sender_avatar': get_user_avatar_url(self.user) or '',
                'reply_to_id': str(reply_to_msg.id) if reply_to_msg else None,
                'reply_preview': reply_preview_data,
            }
        except Exception as e:
            print(f"Error saving message in ChatConsumer: {e}")
            return None

    @database_sync_to_async
    def _mark_messages_read(self):
        from conversations.models import Conversation, ConversationParticipant
        from django.utils import timezone
        try:
            conversation = Conversation.objects.get(id=self.conversation_id)
            conversation.messages.exclude(sender=self.user).update(read=True)
            ConversationParticipant.objects.filter(
                conversation=conversation,
                user=self.user
            ).update(last_read_at=timezone.now())
        except Exception:
            pass

    @database_sync_to_async
    def _edit_message(self, message_id, new_content):
        from conversations.models import Message
        try:
            msg = Message.objects.get(id=message_id, sender=self.user)
            msg.content = new_content
            msg.save()
            return True
        except Message.DoesNotExist:
            return False

    @database_sync_to_async
    def _delete_message(self, message_id, delete_for_all):
        from conversations.models import Message
        try:
            msg = Message.objects.get(id=message_id)
            if msg.sender == self.user or delete_for_all:
                msg.delete()
                return True
            return False
        except Message.DoesNotExist:
            return False
