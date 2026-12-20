from rest_framework.permissions import BasePermission, SAFE_METHODS

from utils.enums import Status


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.method in SAFE_METHODS or request.user.is_staff
        )


class CanEditAlternative(BasePermission):
    def has_object_permission(self, request, view, obj):
        question = obj.question
        return request.user.is_staff or (
            question.status == Status.PENDING
            and question.submitted_by_id == request.user.pk
        )
