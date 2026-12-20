from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        # Tokens issued before this migration belong to session version zero.
        if validated_token.get("session_version", 0) != user.session_version:
            raise InvalidToken("Sessão encerrada. Faça login novamente.")
        return user


class SessionRefreshToken(RefreshToken):
    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        token["session_version"] = user.session_version
        return token

    def verify(self):
        super().verify()
        SessionJWTAuthentication().get_user(self)


class SessionRefreshSerializer(TokenRefreshSerializer):
    token_class = SessionRefreshToken
