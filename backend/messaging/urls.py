from django.urls import path, include
from backend.routers import OptionalSlashRouter
from .views import ConversationViewSet

router = OptionalSlashRouter()
router.register(r'conversations', ConversationViewSet, basename='conversation')

urlpatterns = [
    path('', include(router.urls)),
]
