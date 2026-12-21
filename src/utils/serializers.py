from rest_framework.serializers import CharField, Serializer


class MessageResponseSerializer(Serializer):
    message = CharField()
