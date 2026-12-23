from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView, get_object_or_404
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from utils.pagination import StandardResultsSetPagination

from .closure import expire_due, generated_attempts
from .execution import items_for, open_attempts, require_time, update_item
from .execution_serializers import (
    ActiveExamSerializer,
    AnswerInput,
    ExamItemSerializer,
    FlagInput,
    StartInput,
)
from .generation import InsufficientQuestions, generate_exam
from .results import HistorySerializer
from .serializers import ExamAvailabilitySerializer


class ExamCollection(ListAPIView):
    serializer_class = HistorySerializer
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return generated_attempts().none()
        expire_due(user=self.request.user)
        return (
            generated_attempts()
            .filter(user=self.request.user, end_date__isnull=False)
            .order_by("-end_date", "-pk")
        )

    parser_classes = [JSONParser]

    @extend_schema(
        request=StartInput, responses={201: ActiveExamSerializer, 422: ExamAvailabilitySerializer}
    )
    def post(self, request):
        selection = StartInput(data=request.data)
        selection.is_valid(raise_exception=True)
        try:
            attempt = generate_exam(user=request.user, **selection.validated_data)
        except InsufficientQuestions as exc:
            return Response(exc.availability, status=422)
        return Response(ActiveExamSerializer(attempt).data, status=201)


class CurrentExam(APIView):
    @extend_schema(responses=ActiveExamSerializer)
    def get(self, request):
        attempt = get_object_or_404(open_attempts(request.user), deadline__gt=timezone.now())
        return Response(ActiveExamSerializer(attempt).data)


class ExamItems(APIView):
    @extend_schema(responses=ExamItemSerializer(many=True))
    def get(self, request, exam_id):
        attempt = get_object_or_404(open_attempts(request.user), pk=exam_id)
        require_time(attempt)
        return Response(ExamItemSerializer(items_for(attempt), many=True).data)


class ItemUpdate(APIView):
    parser_classes = [JSONParser]

    def save_item(self, request, exam_id, item_id, serializer):
        data = serializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = update_item(
            user=request.user, exam_id=exam_id, item_id=item_id, **data.validated_data
        )
        return Response(ExamItemSerializer(item).data)


class ExamAnswer(ItemUpdate):
    @extend_schema(request=AnswerInput, responses=ExamItemSerializer)
    def put(self, request, exam_id, item_id):
        return self.save_item(request, exam_id, item_id, AnswerInput)


class ExamFlag(ItemUpdate):
    @extend_schema(request=FlagInput, responses=ExamItemSerializer)
    def patch(self, request, exam_id, item_id):
        return self.save_item(request, exam_id, item_id, FlagInput)
