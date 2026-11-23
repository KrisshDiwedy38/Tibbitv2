import json
import time
from collections import deque
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from .models import Conversation, Message
from .realtime import MAX_MESSAGE_LENGTH, group_name, message_event, redeem_ticket

User = get_user_model()

# Per-connection flood limit: at most this many messages per window.
RATE_LIMIT_MESSAGES = 20
RATE_LIMIT_WINDOW_SECONDS = 10


class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.conversation_id = self.scope['url_route']['kwargs']['conversation_id']
        self.room_group_name = group_name(self.conversation_id)
        self.recent_sends = deque()

        self.user = await self._authenticate()
        if self.user is None:
            await self.close(code=4001)
            return

        if not await self._is_participant(self.user, self.conversation_id):
            await self.close(code=4003)
            return

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        await self.accept()

    async def disconnect(self, close_code):
        # connect() may have closed before joining the group.
        if getattr(self, 'room_group_name', None) and getattr(self, 'user', None):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive(self, text_data=None, bytes_data=None):
        # Everything from the socket is untrusted: validate shape and size before
        # it gets near the database. Bad frames get an error reply, not a crash.
        content = self._parse_message(text_data)
        if content is None:
            await self._send_error(f"Send JSON like {{\"message\": \"...\"}} with 1 to {MAX_MESSAGE_LENGTH} characters.")
            return

        if self._rate_limited():
            await self._send_error("You're sending messages too fast. Wait a few seconds.")
            return

        # sender is always the authenticated connection's user — never trust
        # a client-supplied id, or anyone could post messages as anyone else.
        event = await self._save_message(self.user.id, self.conversation_id, content)
        await self.channel_layer.group_send(self.room_group_name, event)

    async def chat_message(self, event):
        await self.send(text_data=json.dumps({'type': 'message', **event['message']}))

    @staticmethod
    def _parse_message(text_data):
        """The trimmed message text, or None if the frame is malformed."""
        if not text_data or len(text_data) > MAX_MESSAGE_LENGTH * 2:
            return None
        try:
            data = json.loads(text_data)
        except ValueError:
            return None
        message = data.get('message') if isinstance(data, dict) else None
        if not isinstance(message, str):
            return None
        message = message.strip()
        if not 1 <= len(message) <= MAX_MESSAGE_LENGTH:
            return None
        return message

    def _rate_limited(self):
        now = time.monotonic()
        while self.recent_sends and now - self.recent_sends[0] > RATE_LIMIT_WINDOW_SECONDS:
            self.recent_sends.popleft()
        if len(self.recent_sends) >= RATE_LIMIT_MESSAGES:
            return True
        self.recent_sends.append(now)
        return False

    async def _send_error(self, error):
        await self.send(text_data=json.dumps({'type': 'error', 'error': error}))

    async def _authenticate(self):
        # Production: a single-use ticket from POST .../ws_ticket/, because the
        # socket server is on another domain and never receives the site's cookie.
        query = parse_qs(self.scope.get('query_string', b'').decode())
        ticket = (query.get('ticket') or [None])[0]
        if ticket:
            user_id = await database_sync_to_async(redeem_ticket)(ticket, self.conversation_id)
            return await self._get_user(user_id) if user_id else None

        # Same-origin fallback (local dev): the access_token cookie, validated the
        # same way CookieJWTAuthentication does for REST.
        headers = dict(self.scope.get('headers') or [])
        cookie_header = headers.get(b'cookie', b'').decode()
        cookies = {}
        for part in cookie_header.split(';'):
            if '=' in part:
                key, value = part.strip().split('=', 1)
                cookies[key] = value

        raw_token = cookies.get('access_token')
        if not raw_token:
            return None

        try:
            validated = AccessToken(raw_token)
            return await self._get_user(validated['user_id'])
        except (TokenError, KeyError):
            return None

    @database_sync_to_async
    def _get_user(self, user_id):
        try:
            return User.objects.get(id=user_id, is_active=True)
        except User.DoesNotExist:
            return None

    @database_sync_to_async
    def _is_participant(self, user, conversation_id):
        try:
            return Conversation.objects.filter(
                Q(buyer=user) | Q(seller=user), id=conversation_id
            ).exists()
        except (ValueError, TypeError):
            return False

    @database_sync_to_async
    def _save_message(self, sender_id, conversation_id, content):
        message = Message.objects.create(
            sender_id=sender_id,
            conversation_id=conversation_id,
            content=content
        )
        # Same as the REST send: bump updated_at so the chat moves to the top of lists.
        Conversation.objects.filter(pk=conversation_id).update(updated_at=message.timestamp)
        return message_event(Message.objects.select_related('sender').get(pk=message.pk))
