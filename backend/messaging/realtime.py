"""
Live delivery of chat messages, shared by the WebSocket consumer and the REST API.

Every saved message is published to its conversation's group. With the Redis
channel layer, a message sent through the REST API on Vercel still reaches
sockets held open by the separate socket server, and the reverse.
"""
import logging
import secrets

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache

from .serializers import MessageSerializer

logger = logging.getLogger(__name__)

TICKET_TTL_SECONDS = 30
MAX_MESSAGE_LENGTH = 2000


def group_name(conversation_id):
    return f"chat_{conversation_id}"


def message_event(message):
    """Channel-layer event carrying the same JSON the REST API returns for a message."""
    return {"type": "chat_message", "message": MessageSerializer(message).data}


def broadcast_message(message):
    """
    Best effort: the message is already saved, so if Redis is unreachable the
    clients still get it from their 8 s polling fallback. Never fail the request.
    """
    try:
        async_to_sync(get_channel_layer().group_send)(group_name(message.conversation_id), message_event(message))
    except Exception:
        logger.exception("Live broadcast failed for message %s", message.pk)


def issue_ticket(user_id, conversation_id):
    """
    Short-lived, single-use proof of identity for opening a socket.

    The socket server lives on a different domain from the site, so the browser
    won't send it the auth cookie. Instead the page asks the API (where the cookie
    does work) for a ticket and passes it in the socket URL. It is random, expires
    in 30 s, works once, and only for this user and this conversation, so a ticket
    leaked through a log or browser history is useless.
    """
    ticket = secrets.token_urlsafe(32)
    cache.set(f"ws_ticket:{ticket}", f"{user_id}:{conversation_id}", timeout=TICKET_TTL_SECONDS)
    return ticket


def redeem_ticket(ticket, conversation_id):
    """Return the user id if the ticket is valid for this conversation, consuming it."""
    if not ticket:
        return None
    key = f"ws_ticket:{ticket}"
    value = cache.get(key)
    # delete() is atomic in Redis: if two connections race with the same ticket,
    # only one gets a truthy result, so a ticket can never be used twice.
    if not value or not cache.delete(key):
        return None
    user_id, _, ticket_conversation = value.partition(":")
    if ticket_conversation != str(conversation_id):
        return None
    return int(user_id)
