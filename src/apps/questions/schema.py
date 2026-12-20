from drf_spectacular.utils import OpenApiResponse, extend_schema_view, extend_schema

from .serializers import QuestionSerializer
from .submissions import MultipartSubmissionSerializer, QuestionSubmissionSerializer

question_schema = extend_schema_view(
    list=extend_schema(
        summary="List questions",
        description="List approved questions for authenticated users. Author and reviewer IDs are private."
    ),
    create=extend_schema(
        summary="Create a question",
        description=(
            "Cria uma pendência com autoria automática. Envie alternatives com todas as opções "
            "e sources opcionais. Para arquivos, use payload em JSON e repita o campo images. "
            "Cada sources[].image referencia um índice de images a partir de zero. "
            "Sem alternatives, mantém a criação por etapas."
        ),
        request={
            "application/json": QuestionSubmissionSerializer,
            "multipart/form-data": MultipartSubmissionSerializer,
        },
        responses={
            201: QuestionSerializer,
            400: OpenApiResponse(description="Submissão inválida. Nenhum dado foi gravado."),
        },
    ),
    retrieve=extend_schema(
        summary="Retrieve a question",
        description="Retrieve a single question by its ID."
    ),
    update=extend_schema(
        summary="Update a question",
        description="Update all fields of a question object."
    ),
    partial_update=extend_schema(
        summary="Partially update a question",
        description="Update some fields of a question object."
    ),
)

pending_questions_schema = extend_schema_view(
    list=extend_schema(
        summary="List all user's pending questions",
        description="Retrieves all the user's pending questions",
    ),
    retrieve=extend_schema(
        summary="Retrieve a specific submitted question",
        description="Retrieve a single pending question submitted by the user",
    ),
    update=extend_schema(
        summary="Update a pending question",
        description="Updates a single pending question submitted by the user",
    ),
    partial_update=extend_schema(
        summary="Update a pending question",
        description="Updates a single pending question submitted by the user",
    ),
    destroy=extend_schema(
        summary="Delete a pending question",
        description="Deletes a single pending question submitted by the user",
    ),
)

review_questions_schema = extend_schema_view(
    list=extend_schema(
        summary="List all pending questions to be reviewed",
        description="Staff only. List pending questions with author information.",
    ),
    retrieve=extend_schema(
        summary="Retrieve a specific pending question",
        description="Retrieve a single pending question to be reviewed",
    ),
    update=extend_schema(
        summary="Update a pending question after review",
        description="Updates a pending question after it gets reviewed by an admin",
    ),
    partial_update=extend_schema(
        summary="Partially updates a pending question after review",
        description="Partially updates a pending question after it gets reviewed by an admin",
    ),
)

ALTERNATIVE_ACCESS = "Staff or the author of a pending question."


alternative_schema = extend_schema_view(
    list=extend_schema(
        summary="List alternatives",
        description="Retrieve a list of alternatives. Staff users may filter by question ID using the `?question_id=` parameter.",
        tags=["alternatives"]
    ),
    create=extend_schema(
        summary="Create an alternative",
        description=ALTERNATIVE_ACCESS,
        tags=["alternatives"]
    ),
    retrieve=extend_schema(
        summary="Retrieve an alternative",
        description="Retrieve a single alternative by its ID.",
        tags=["alternatives"]
    ),
    destroy=extend_schema(
        summary="Delete an alternative",
        description=ALTERNATIVE_ACCESS,
        tags=["alternatives"]
    ),
    update=extend_schema(
        summary="Update an alternative",
        description=ALTERNATIVE_ACCESS,
        tags=["alternatives"]
    ),
    partial_update=extend_schema(
        summary="Partially update an alternative",
        description=ALTERNATIVE_ACCESS,
        tags=["alternatives"]
    ),
)
