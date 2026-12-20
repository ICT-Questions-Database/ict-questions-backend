from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework.generics import CreateAPIView, GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.users.serializers import UserSerializer
from utils.errors import GenericError
from .schemas import (
    forgot_password_schema,
    login_schema,
    logout_schema,
    register_schema,
    resend_schema,
    reset_password_schema,
    verify_email_schema,
)

from .serializers import (
    ForgotPasswordSerializer,
    ResendVerificationSerializer,
    ResetPasswordSerializer,
    UserLoginSerializer,
    UserLogoutSerializer,
    UserRegistrationSerializer,
    VerifyEmailSerializer,
)
from .recovery import reset_password
from .session_tokens import SessionRefreshToken
from .tasks import schedule_password_reset, schedule_verification
from .verification import confirm_email, eligible_recipients


@register_schema
class RegisterView(CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = UserRegistrationSerializer

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)

        return Response(
            {
                "message": _(
                    "Conta criada. Confirme seu e-mail e aguarde a aprovação da administração."
                ),
                "data": serializer.data,
            },
            status=201,
        )
    
    def perform_create(self, serializer):
        user = serializer.save()
        schedule_verification(user.pk)
    

@login_schema
class LoginView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = UserLoginSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        
        refresh = SessionRefreshToken.for_user(user)

        return Response(
            {
                "message": _("Login realizado com sucesso."),
                "data": UserSerializer(user).data,
                "tokens": {
                    "access": str(refresh.access_token),
                    "refresh": str(refresh),
                },
            },
            status=200,
        )
    

@logout_schema
class LogoutView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserLogoutSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            {
                "message": _("Logout realizado com sucesso."),
            },
            status=200
        )


@verify_email_schema
class VerifyEmailView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = VerifyEmailSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not confirm_email(serializer.validated_data["token"]):
            raise GenericError(400, "Código inválido ou expirado.", "invalid_verification_token")
        return Response({"message": _("E-mail confirmado. Aguarde a aprovação da administração.")})


@resend_schema
class ResendVerificationView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = ResendVerificationSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_id = (
            eligible_recipients()
            .filter(email=serializer.validated_data["email"])
            .values_list("pk", flat=True)
            .first()
        )
        if user_id is not None:
            schedule_verification(user_id)
        return Response(
            {"message": _("Se houver um cadastro pendente de confirmação, enviaremos um e-mail.")},
            status=202,
        )


class RecoveryThrottle(AnonRateThrottle):
    scope = "password_recovery"
    rate = "20/min"


@forgot_password_schema
class ForgotPasswordView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [RecoveryThrottle]
    serializer_class = ForgotPasswordSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule_password_reset(serializer.validated_data["email"])
        return Response(
            {"message": _("Se a conta estiver habilitada, enviaremos um código por e-mail.")},
            status=202,
        )


@reset_password_schema
class ResetPasswordView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [RecoveryThrottle]
    serializer_class = ResetPasswordSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reset_password(**serializer.validated_data)
        return Response({"message": _("Senha redefinida. Faça login novamente.")})
