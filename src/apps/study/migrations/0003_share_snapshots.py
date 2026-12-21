from itertools import groupby

from django.db import migrations


def current_content(question):
    return {
        "text": question.text,
        "track": question.track,
        "level": question.level,
        "question_type": question.question_type,
        "alternatives": [
            {
                "id": item.pk, "position": item.position, "text": item.text,
                "is_correct": item.is_correct,
                "explanation": item.explanation if item.explanation_at else "",
            }
            for item in question.alternatives.all()
        ],
    }


def share_snapshots(apps, schema_editor):
    db = schema_editor.connection.alias
    attempts = apps.get_model("study", "StudyAttempt").objects.using(db)
    versions = apps.get_model("questions", "QuestionVersion").objects.using(db)
    questions = apps.get_model("questions", "Question").objects.using(db)

    # Old records have no publication timestamp. Preserve the first observation
    # of each consecutive version, across all users of the same question.
    rows = attempts.order_by("question_id", "answered_at", "pk").iterator(chunk_size=500)
    for question_id, history in groupby(rows, key=lambda row: row.question_id):
        existing = list(versions.filter(question_id=question_id).order_by("version"))
        number = existing[-1].version if existing else 0
        latest = None
        batch = []
        for row in history:
            if latest is None or row.snapshot != latest.content:
                # A partial rollback may have left published versions in place.
                previous = latest.version if latest else 0
                latest = next((v for v in existing if v.version > previous and v.content == row.snapshot), None)
                if latest is None:
                    number += 1
                    latest = versions.create(
                        question_id=question_id, version=number,
                        content=row.snapshot, created_at=row.answered_at,
                    )
            row.question_version_id = latest.pk
            batch.append(row)
            if len(batch) == 500:
                attempts.bulk_update(batch, ["question_version"])
                batch.clear()
        if batch:
            attempts.bulk_update(batch, ["question_version"])

    approved = questions.filter(status="approved").prefetch_related("alternatives", "versions")
    batch = []
    for question in approved.iterator(chunk_size=250):
        latest = max(question.versions.all(), key=lambda v: v.version, default=None)
        content = current_content(question)
        if latest is None or latest.content != content:
            batch.append(versions.model(
                question_id=question.pk, version=latest.version + 1 if latest else 1, content=content,
            ))
        if len(batch) == 250:
            versions.bulk_create(batch)
            batch.clear()
    if batch:
        versions.bulk_create(batch)


def restore_snapshots(apps, schema_editor):
    db = schema_editor.connection.alias
    attempts = apps.get_model("study", "StudyAttempt").objects.using(db)
    rows = attempts.select_related("question_version").order_by("pk")
    batch = []
    for row in rows.iterator(chunk_size=250):
        row.snapshot = row.question_version.content
        batch.append(row)
        if len(batch) == 250:
            attempts.bulk_update(batch, ["snapshot"])
            batch.clear()
    if batch:
        attempts.bulk_update(batch, ["snapshot"])


class Migration(migrations.Migration):
    dependencies = [("study", "0002_version_reference")]
    operations = [migrations.RunPython(share_snapshots, restore_snapshots)]
