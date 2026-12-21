from drf_spectacular.utils import extend_schema, extend_schema_view

exam_attempt_schema = extend_schema_view(
    list=extend_schema(
        summary="List your exam attempts",
        description="Only attempts owned by the authenticated user are visible.",
    ),
    retrieve=extend_schema(
        summary="Retrieve your exam attempt",
        description="Only the owner can retrieve an attempt.",
    ),
    start_exam=extend_schema(
        summary="Creates an exam instance",
        description="Creates an exam instance to be completed.",
    ),
    finish_exam=extend_schema(
        summary="Close a legacy exam without changing its grade",
        request=None,
        description="Only the owner can finish an attempt.",
    ),
)

exam_question_schema = extend_schema_view(
    list=extend_schema(
        summary="Lists all authenticated user questions",
        description="Lists all authenticated user questions at once.",
    ),
    retrieve=extend_schema(
        summary="Retrieve a specific question",
        description="Retrieve a specific question from the authenticated user.",
    ),
    create=extend_schema(
        summary="Link a question to your exam attempt",
        description="Staff only. The attempt must belong to the authenticated user.",
    ),
)
