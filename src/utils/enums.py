from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _


class Track(TextChoices):
    CLOUD = "cloud", _("Cloud")
    NETWORK = "network", _("Network")
    COMPUTING = "computing", _("Computing")


class Level(TextChoices):
    HCIA = "hcia", _("HCIA")
    HCIP = "hcip", _("HCIP")
    HCIE = "hcie", _("HCIE")


class Status(TextChoices):
    ARCHIVED = "archived", "Archived"
    CHANGES_REQUESTED = "changes_requested", _("Changes requested")
    DUPLICATE = "duplicate", _("Duplicate")
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")


class QuestionType(TextChoices):
    SINGLE_ANSWER = "single_answer", _("Single Answer")
    MULTIPLE_ANSWER = "multiple_answer", _("Multiple Answer")
    TRUE_FALSE = "true_false", _("True/False")


class SourceStatus(TextChoices):
    PENDING = "pending", _("Pending")
    VALIDATED = "validated", _("Validated")
    REJECTED = "rejected", _("Rejected")
