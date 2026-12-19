from rest_framework.permissions import BasePermission, SAFE_METHODS

class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return request.user.is_authenticated
        return request.user.is_authenticated and request.user.is_staff
    

class IsAdminOrReadCreateOnly(BasePermission):
    """
    GET E POST: permitido pra qualquer um
    PUT, PATCH, DELETE: apenas admins
    """
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        
        if request.method == "POST":
            return True
        
        return request.user and request.user.is_staff


