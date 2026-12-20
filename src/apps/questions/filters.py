import django_filters
from django.db.models import Exists, OuterRef, Q

from utils.enums import Level, QuestionType, Track
from .models import Alternative, Question


class QuestionFilter(django_filters.FilterSet):
    track = django_filters.MultipleChoiceFilter(choices=Track.choices)
    level = django_filters.MultipleChoiceFilter(choices=Level.choices)
    question_type = django_filters.MultipleChoiceFilter(choices=QuestionType.choices)
    has_answer = django_filters.BooleanFilter(field_name="has_answer_key")
    text = django_filters.CharFilter(field_name="text", lookup_expr="icontains")
    search = django_filters.CharFilter(method="search_content", label="Enunciado ou alternativa")

    def search_content(self, queryset, name, value):
        matches = Alternative.objects.filter(question_id=OuterRef("pk"), text__icontains=value)
        return queryset.filter(Q(text__icontains=value) | Exists(matches))

    class Meta:
        model = Question
        fields = ["track", "level", "question_type", "has_answer_key", "has_answer", "text"]
