from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import BasePermission


class CanEditAlternative(BasePermission):
    def has_object_permission(self, request, view, obj):
        question = obj.question
        return request.user.is_staff or (
            question.status in question.AUTHOR_EDITABLE
            and question.submitted_by_id == request.user.pk
        )


class CanConsultQuestions(BasePermission):
    message = "Finalize o simulado para consultar questões."

    def has_permission(self, request, view):
        from apps.exams.models import ExamAttempt

        return not ExamAttempt.objects.filter(
            Q(deadline__isnull=True) | Q(deadline__gt=timezone.now()),
            user=request.user,
            end_date__isnull=True,
        ).exists()
