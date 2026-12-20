from rest_framework.permissions import BasePermission


class CanEditAlternative(BasePermission):
    def has_object_permission(self, request, view, obj):
        question = obj.question
        return request.user.is_staff or (
            question.status in question.AUTHOR_EDITABLE
            and question.submitted_by_id == request.user.pk
        )
