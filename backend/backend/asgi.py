"""
ASGI entry point: HTTP plus the chat WebSocket. Run on a persistent host with
    daphne -b 0.0.0.0 -p $PORT backend.asgi:application
(Vercel's serverless functions can't hold a socket open, so Vercel keeps serving
the REST API through wsgi.py.)
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
# Must run before anything imports models: it sets Django up. Importing
# messaging.routing first (it pulls in consumers -> models) raised
# AppRegistryNotReady whenever this module was started directly by daphne.
django_asgi_app = get_asgi_application()

from django.conf import settings  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import OriginValidator  # noqa: E402

import messaging.routing  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # The browser always sends Origin on a WebSocket handshake. Only our own
    # frontend may open one, which blocks cross-site WebSocket hijacking (another
    # site opening a socket from a logged-in student's browser). The socket host
    # differs from the frontend host, so ALLOWED_HOSTS (what the stock
    # AllowedHostsOriginValidator checks) is the wrong list here.
    # Auth happens in ChatConsumer.connect (single-use ticket or JWT cookie).
    "websocket": OriginValidator(
        URLRouter(messaging.routing.websocket_urlpatterns),
        [origin.strip() for origin in settings.CORS_ALLOWED_ORIGINS if origin.strip()],
    ),
})
