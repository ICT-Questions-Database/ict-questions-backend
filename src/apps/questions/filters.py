import django_filters

from utils.enums import Level, QuestionType, Track
from .models import Question


class QuestionFilter(django_filters.FilterSet):
    track = django_filters.MultipleChoiceFilter(choices=Track.choices)
    level = django_filters.MultipleChoiceFilter(choices=Level.choices)
    question_type = django_filters.MultipleChoiceFilter(choices=QuestionType.choices)
    has_answer = django_filters.BooleanFilter(field_name="has_answer_key")
    text = django_filters.CharFilter(field_name="text", lookup_expr="icontains")

    class Meta:
        model = Question
        fields = ["track", "level", "question_type", "has_answer_key", "has_answer", "text"]
