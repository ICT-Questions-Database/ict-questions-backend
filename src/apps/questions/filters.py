import django_filters
from django.db.models import Exists, OuterRef, Q, Subquery

from utils.enums import Level, QuestionType, Track

from .models import Alternative, Question


class QuestionFilter(django_filters.FilterSet):
    track = django_filters.MultipleChoiceFilter(distinct=False, choices=Track.choices)
    level = django_filters.MultipleChoiceFilter(distinct=False, choices=Level.choices)
    question_type = django_filters.MultipleChoiceFilter(
        distinct=False, choices=QuestionType.choices
    )
    has_answer = django_filters.BooleanFilter(field_name="has_answer_key")
    text = django_filters.CharFilter(field_name="text", lookup_expr="icontains")
    search = django_filters.CharFilter(method="search_content", label="Enunciado ou alternativa")

    answer_status = django_filters.ChoiceFilter(
        method="filter_answer_status",
        choices=[
            ("answered", "Já respondidas"),
            ("unanswered", "Nunca respondidas"),
            ("incorrect", "Última resposta incorreta"),
        ],
    )

    def filter_answer_status(self, queryset, name, value):
        attempts = self.request.user.study_attempts.filter(question_id=OuterRef("pk"))
        if value == "incorrect":
            latest = attempts.order_by("-answered_at", "-pk").values("is_correct")[:1]
            return queryset.alias(last_correct=Subquery(latest)).filter(last_correct=False)
        return queryset.filter(Exists(attempts) if value == "answered" else ~Exists(attempts))

    def search_content(self, queryset, name, value):
        matches = Alternative.objects.filter(question_id=OuterRef("pk"), text__icontains=value)
        return queryset.filter(Q(text__icontains=value) | Exists(matches))

    class Meta:
        model = Question
        fields = ["track", "level", "question_type", "has_answer_key", "has_answer", "text"]
