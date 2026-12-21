from django.urls import path

from .closure_views import AbandonExam, FinishExam
from .execution_views import CurrentExam, ExamAnswer, ExamFlag, ExamItems, StartExam
from .views import (
    ExamAttemptViewSet,
    ExamAvailabilityView,
    ExamConfigurationListView,
    ExamQuestionViewSet,
)

urlpatterns = [
    path("<int:exam_id>/finish/", FinishExam.as_view(), name="exam-finish"),
    path("<int:exam_id>/abandon/", AbandonExam.as_view(), name="exam-abandon"),
    path("", StartExam.as_view(), name="exam-start"),
    path("current/", CurrentExam.as_view(), name="exam-current"),
    path("<int:exam_id>/questions/", ExamItems.as_view(), name="exam-items"),
    path("<int:exam_id>/questions/<int:item_id>/answer/", ExamAnswer.as_view(), name="exam-answer"),
    path("<int:exam_id>/questions/<int:item_id>/flag/", ExamFlag.as_view(), name="exam-flag"),
    path("availability/", ExamAvailabilityView.as_view(), name="exam-availability"),
    path("configurations/", ExamConfigurationListView.as_view(), name="examconfiguration-list"),
    # ExamAttempt
    path("exam_attempts/", ExamAttemptViewSet.as_view({"get": "list"}), name="examattempt-list"),
    path(
        "exam_attempts/<int:pk>/",
        ExamAttemptViewSet.as_view({"get": "retrieve"}),
        name="examattempt-detail",
    ),
    path(
        "exam_attempts/start_exam/",
        ExamAttemptViewSet.as_view({"post": "start_exam"}),
        name="examattempt-start-exam",
    ),
    path(
        "exam_attempts/<int:pk>/finish_exam/",
        ExamAttemptViewSet.as_view({"patch": "finish_exam"}),
        name="examattempt-finish-exam",
    ),
    # ExamQuestion
    path(
        "exam_questions/",
        ExamQuestionViewSet.as_view({"get": "list", "post": "create"}),
        name="examquestion-list",
    ),
    path(
        "exam_questions/<int:pk>/",
        ExamQuestionViewSet.as_view({"get": "retrieve"}),
        name="examquestion-detail",
    ),
]
