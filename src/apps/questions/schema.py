from drf_spectacular.utils import extend_schema_view, extend_schema

question_schema = extend_schema_view(
    list=extend_schema(
        summary="List questions",
        description="List approved questions for authenticated users. Author and reviewer IDs are private."
    ),
    create=extend_schema(
        summary="Create a question",
        description="Submit a pending question as the authenticated user. Authorship and review fields are server-managed."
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

correct_answers_sources_schema = extend_schema_view(
    list=extend_schema(
        summary="List correct answer sources",
        description="Supply question_id. Students can read approved questions’ sources and their own pending submissions’ sources.",
        tags=["correct_answers_sources"]
    ),
    create=extend_schema(
        summary="Create a correct answer source",
        description="Staff only. Create a new correct answer source object.",
        tags=["correct_answers_sources"]
    ),
    retrieve=extend_schema(
        summary="Retrieve a correct answer source",
        description="Supply question_id. The same visibility rules apply as for the source list.",
        tags=["correct_answers_sources"]
    ),
    destroy=extend_schema(
        summary="Delete a correct answer source",
        description="Staff only. Delete a correct answer source object by its ID.",
        tags=["correct_answers_sources"]
    ),
    update=extend_schema(
        summary="Update a correct answer source",
        description="Staff only. Update all fields of a correct answer source object.",
        tags=["correct_answers_sources"]
    ),
    partial_update=extend_schema(
        summary="Partially update a correct answer source",
        description="Staff only. Update some fields of a correct answer source object.",
        tags=["correct_answers_sources"]
    ),
)
