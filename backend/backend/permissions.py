from rest_framework import permissions

class IsOwnerOrReadOnly(permissions.BasePermission):
    """
    Read access for anyone; write access only for the object's seller.
    Only listings use this today; add other owner fields when another model needs it.
    """

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return obj.seller == request.user
