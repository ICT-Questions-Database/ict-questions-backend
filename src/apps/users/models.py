from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db.models import (
    CASCADE,
    SET_NULL,
    BooleanField,
    CharField,
    CheckConstraint,
    DateTimeField,
    EmailField,
    ForeignKey,
    Model,
    PositiveIntegerField,
    Q,
    TextChoices,
)
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.exams.models import ExamAttempt
from apps.questions.models import Alternative, Question


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        """
        Cria e salva um usuário com o email e senha fornecidos.
        """
        if not email:
            raise ValueError("O email é obrigatório")

        email = self.normalize_email(email)
        # Explicit activation by trusted provisioning (including createsuperuser).
        # Public registration never accepts is_active or approval_status.
        if extra_fields.get("is_active"):
            extra_fields.setdefault("approval_status", self.model.ApprovalStatus.APPROVED)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """
        Cria e salva um superusuário com o email e senha fornecidos.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class AbstractUser(AbstractBaseUser, PermissionsMixin):
    username_validator = UnicodeUsernameValidator()

    name = CharField(max_length=256)
    email = EmailField(unique=True)

    is_staff = BooleanField(
        default=False,
        help_text=_("Designates whether the user can log into this admin site."),
    )
    is_active = BooleanField(
        default=False,
        help_text=_(
            "Designates whether this user should be treated as active. "
            "Unselect this instead of deleting accounts."
        ),
    )

    created_at = DateTimeField(default=timezone.now)
    updated_at = DateTimeField(auto_now=True, null=True)

    objects = CustomUserManager()

    EMAIL_FIELD = "email"
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email)


class User(AbstractUser):
    class ApprovalStatus(TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    approval_status = CharField(
        max_length=8, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING
    )
    reviewed_by = ForeignKey(
        "self", null=True, blank=True, on_delete=SET_NULL, related_name="reviewed_accounts"
    )
    reviewed_at = DateTimeField(null=True, blank=True)
    email_verified_at = DateTimeField(null=True, blank=True, editable=False)
    verification_sent_at = DateTimeField(null=True, blank=True, editable=False)
    password_reset_sent_at = DateTimeField(null=True, blank=True, editable=False)
    session_version = PositiveIntegerField(default=0, editable=False)

    class Meta:
        db_table = "users"
        constraints = [
            CheckConstraint(
                condition=Q(is_active=False) | Q(approval_status="approved"),
                name="active_user_requires_approval",
            ),
        ]

    def __str__(self):
        return self.email


class UserAnswers(Model):
    user = ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE)
    exam_attempt = ForeignKey(ExamAttempt, on_delete=CASCADE)
    question = ForeignKey(Question, on_delete=CASCADE)
    alternative = ForeignKey(Alternative, on_delete=CASCADE)

    class Meta:
        db_table = "user_answers"
