import django_filters
from django.db.models import CharField, Value
from django.db.models.functions import Cast, Concat, MD5

from apps.questions.filters import QuestionFilter


class StudyQuestionFilter(QuestionFilter):
    ordering = django_filters.ChoiceFilter(
        method="order_questions",
        choices=[("oldest", "Mais antigas"), ("newest", "Mais recentes"), ("random", "Aleatória")],
    )
    seed = django_filters.CharFilter(method="keep_seed", max_length=64)

    def keep_seed(self, queryset, name, value):
        return queryset  # Used only by order_questions.

    def order_questions(self, queryset, name, value):
        if value == "random":
            seed = self.form.cleaned_data.get("seed") or str(self.request.user.pk)
            shuffle = MD5(Concat(Value(seed + ":"), Cast("pk", CharField())))
            return queryset.order_by(shuffle, "pk")
        if value == "newest":
            return queryset.order_by("-created_at", "-pk")
        return queryset
