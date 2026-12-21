from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.serializers import CharField, Serializer

from apps.users.serializers import UserSerializer
from utils.serializers import MessageResponseSerializer


class TokenPairSerializer(Serializer):
    access = CharField()
    refresh = CharField()


class RegisterResponseSerializer(Serializer):
    message = CharField()
    data = UserSerializer()


class LoginResponseSerializer(Serializer):
    message = CharField()
    data = UserSerializer()
    tokens = TokenPairSerializer()


register_schema = extend_schema_view(
    post=extend_schema(
        summary="Registra um usuário no sistema",
        description="Registra um usuário. A conta exige confirmação por e-mail e aprovação administrativa.",
        responses={
            201: RegisterResponseSerializer,
        },
    )
)


login_schema = extend_schema_view(
    post=extend_schema(
        summary="Autentica o usuário no sistema",
        description="Faz a autenticação do usuário e devolve os tokens",
        responses={
            200: LoginResponseSerializer,
        },
    )
)


logout_schema = extend_schema_view(
    post=extend_schema(
        summary="Faz o logout seguro do usuário no sistema",
        description="Realiza o logout do usuário colocando o token na blacklist",
        responses={
            200: MessageResponseSerializer,
        },
    )
)


verify_email_schema = extend_schema_view(
    post=extend_schema(
        summary="Confirma o e-mail com o código recebido",
        description="Consome o código uma única vez. A conta continua aguardando aprovação.",
        responses={
            200: MessageResponseSerializer,
            400: OpenApiResponse(description="Código inválido ou expirado"),
        },
    )
)


resend_schema = extend_schema_view(
    post=extend_schema(
        summary="Solicita outro código de confirmação",
        description="Retorna a mesma mensagem para qualquer endereço válido.",
        responses={202: MessageResponseSerializer},
    )
)


class SessionJWTScheme(SimpleJWTScheme):
    target_class = "apps.authentication.session_tokens.SessionJWTAuthentication"


forgot_password_schema = extend_schema_view(
    post=extend_schema(
        summary="Solicita um código de recuperação de senha",
        description="Retorna a mesma mensagem para qualquer endereço válido.",
        responses={
            202: MessageResponseSerializer,
            429: OpenApiResponse(description="Limite de solicitações atingido."),
        },
    )
)


reset_password_schema = extend_schema_view(
    post=extend_schema(
        summary="Redefine a senha e encerra as sessões da conta",
        responses={
            200: MessageResponseSerializer,
            400: OpenApiResponse(description="Dados inválidos, código expirado ou senha fraca."),
            429: OpenApiResponse(description="Limite de solicitações atingido."),
        },
    )
)
