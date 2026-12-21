from django.db import migrations
from django.db.models import OuterRef, Subquery


def eligible(content):
    kind = content.get("question_type")
    items = content.get("alternatives", [])
    labels = [item["text"].strip().casefold() for item in items]
    correct = [item for item in items if item["is_correct"]]
    if not all(item.get("explanation", "").strip() for item in correct):
        return False
    if kind == "true_false":
        return sorted(labels) == ["false", "true"] and len(correct) == 1
    if len(labels) != 4 or len(set(labels)) != 4 or "" in labels:
        return False
    return (kind == "single_answer" and len(correct) == 1) or (
        kind == "multiple_answer" and len(correct) >= 2
    )


def populate(apps, schema_editor):
    db = schema_editor.connection.alias
    versions = apps.get_model("questions", "QuestionVersion").objects.using(db)
    questions = apps.get_model("questions", "Question").objects.using(db)
    postgres = schema_editor.connection.vendor == "postgresql"
    # The table lock and trigger change are confined to this atomic migration.
    if postgres:
        schema_editor.execute("ALTER TABLE questions_questionversion DISABLE TRIGGER immutable_question_version")
    ids = []
    for pk, content in versions.values_list("pk", "content").iterator(chunk_size=500):
        if eligible(content):
            ids.append(pk)
        if len(ids) == 500:
            versions.filter(pk__in=ids).update(is_eligible_for_study=True)
            ids.clear()
    if ids:
        versions.filter(pk__in=ids).update(is_eligible_for_study=True)
    if postgres:
        schema_editor.execute("ALTER TABLE questions_questionversion ENABLE TRIGGER immutable_question_version")
    latest = versions.filter(question_id=OuterRef("pk")).order_by("-version")
    questions.filter(status="approved").update(current_version_id=Subquery(latest.values("id")[:1]))


class Migration(migrations.Migration):
    dependencies = [("questions", "0013_current_version")]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
