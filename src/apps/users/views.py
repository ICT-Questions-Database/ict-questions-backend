from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.generics import GenericAPIView, ListAPIView
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from utils.pagination import StandardResultsSetPagination

from .models import User
from .serializers import (
    ApprovalRequestSerializer,
    UserPatchSerializer,
    UserRetrieveSerializer,
    UserReviewSerializer,
)
from .services import review_account


class UserViewSet(GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return UserPatchSerializer
        return UserRetrieveSerializer

    def get(self, request):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)

    def patch(self, request):
        serializer = self.get_serializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=200)


class PendingUserList(ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserReviewSerializer
    pagination_class = StandardResultsSetPagination
    queryset = User.objects.filter(
        email_verified_at__isnull=False,
        approval_status=User.ApprovalStatus.PENDING,
        is_active=False,
    ).order_by("email_verified_at", "pk")


class RejectedUserList(ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserReviewSerializer
    pagination_class = StandardResultsSetPagination
    queryset = User.objects.filter(
        approval_status=User.ApprovalStatus.REJECTED,
    ).order_by("-reviewed_at", "pk")


REVIEW_RESPONSES = {
    200: UserReviewSerializer,
    403: OpenApiResponse(description="Acesso exclusivo da administração."),
    404: OpenApiResponse(description="Cadastro inexistente."),
    409: OpenApiResponse(description="E-mail não confirmado ou decisão desatualizada."),
}


class ApproveUserView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ApprovalRequestSerializer

    @extend_schema(summary="Aprovar cadastro com e-mail confirmado", responses=REVIEW_RESPONSES)
    def post(self, request, pk):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = review_account(
            user_id=pk,
            reviewer=request.user,
            approve=True,
            expected_status=serializer.validated_data["expected_status"],
        )
        return Response(UserReviewSerializer(user).data)


class RejectUserView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserReviewSerializer

    @extend_schema(summary="Rejeitar cadastro pendente", request=None, responses=REVIEW_RESPONSES)
    def post(self, request, pk):
        user = review_account(
            user_id=pk,
            reviewer=request.user,
            approve=False,
            expected_status=User.ApprovalStatus.PENDING,
        )
        return Response(UserReviewSerializer(user).data)
