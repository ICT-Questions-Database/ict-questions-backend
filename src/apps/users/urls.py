from django.urls import path
from rest_framework import routers

from .views import (
    ApproveUserView,
    PendingUserList,
    RejectedUserList,
    RejectUserView,
    UserViewSet,
)

router = routers.DefaultRouter()

urlpatterns = [
    path("me/", UserViewSet.as_view(), name="user_profile"),
    path("pending/", PendingUserList.as_view(), name="user-pending"),
    path("rejected/", RejectedUserList.as_view(), name="user-rejected"),
    path("<int:pk>/approve/", ApproveUserView.as_view(), name="user-approve"),
    path("<int:pk>/reject/", RejectUserView.as_view(), name="user-reject"),
] + router.urls
