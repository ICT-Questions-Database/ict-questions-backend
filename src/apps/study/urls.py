from django.urls import path

from .views import StudyAnswerView, StudyAttemptDetail, StudyAttemptList

urlpatterns = [
    path("questions/<int:pk>/answer/", StudyAnswerView.as_view(), name="study-answer"),
    path("attempts/", StudyAttemptList.as_view(), name="study-attempt-list"),
    path("attempts/<int:pk>/", StudyAttemptDetail.as_view(), name="study-attempt-detail"),
]
