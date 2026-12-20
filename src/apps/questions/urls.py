from rest_framework.routers import DefaultRouter
from .views import (
    QuestionViewSet,
    MySubmissionsViewSet,
    PendingQuestionsViewSet,
    ReviewQuestionsViewSet,
    QuestionReportViewSet,
    AlternativeViewSet,
    CorrectAnswersSourcesViewSet,
)

router = DefaultRouter()

router.register(
    r"correct-answers-source",
    CorrectAnswersSourcesViewSet,
    basename="correct-answers-sources"
)

router.register(
    r"alternatives",
    AlternativeViewSet,
    basename="alternatives"
)

router.register("my-submissions", MySubmissionsViewSet, basename="my-submissions")

router.register(
    r"my-pending",
    PendingQuestionsViewSet,
    basename="my-pending-questions"
)

router.register(
    r"review",
    ReviewQuestionsViewSet,
    basename="review-questions"
)

router.register("reports", QuestionReportViewSet, basename="question-reports")

# Empty prefix must be registered last so its detail route
# (^(?P<pk>[^/.]+)/$) doesn't shadow the routes above.
router.register(
    r"",
    QuestionViewSet,
    basename="questions"
)

urlpatterns = router.urls
