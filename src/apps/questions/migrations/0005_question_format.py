from django.db import migrations, models


def classify_questions(apps, schema_editor):
    Question = apps.get_model("questions", "Question")
    Alternative = apps.get_model("questions", "Alternative")
    db = schema_editor.connection.alias
    questions = Question.objects.using(db).prefetch_related("alternatives").order_by("pk")
    for question in questions.iterator(chunk_size=500):
        items = sorted(question.alternatives.all(), key=lambda item: item.pk)
        for position, item in enumerate(items, start=1):
            item.position = position
        if items:
            Alternative.objects.using(db).bulk_update(items, ["position"])

        texts = [item.text.strip().casefold() for item in items]
        correct = sum(item.is_correct for item in items)
        multiple = question.has_multiple_answers
        boolean = not multiple and sorted(texts) == ["false", "true"]
        if boolean:
            question.question_type = "true_false"
        elif multiple:
            question.question_type = "multiple_answer"
        else:
            question.question_type = "single_answer"

        track = question.track.strip().lower()
        level = question.level.strip().lower()
        known_track = track in {"cloud", "computing", "network"}
        known_level = level in {"hcia", "hcip", "hcie"}
        if known_track:
            question.track = track
        if known_level:
            question.level = level

        if question.has_answer_key:
            valid_key = correct >= 2 if multiple else correct == 1
        else:
            valid_key = correct == 0
        consistent = (
            known_track and known_level and question.text.strip()
            and len(items) == (2 if boolean else 4)
            and len(set(texts)) == len(items) and "" not in texts and valid_key
        )
        if question.status not in {"approved", "pending", "rejected"} or (
            question.status == "approved" and not consistent
        ):
            question.status = "pending"
        question.save(using=db, update_fields=["question_type", "track", "level", "status"])


def restore_multiple_flag(apps, schema_editor):
    Question = apps.get_model("questions", "Question")
    Question.objects.using(schema_editor.connection.alias).filter(
        question_type="multiple_answer"
    ).update(has_multiple_answers=True)


class Migration(migrations.Migration):
    dependencies = [
        ("questions", "0004_rename_approved_at_question_sent_at_and_more"),
    ]
    operations = [
        migrations.RenameField("question", "has_answer", "has_answer_key"),
        migrations.RenameField("question", "sent_at", "created_at"),
        migrations.RenameField("question", "last_update", "updated_at"),
        migrations.AddField("question", "question_type", models.CharField(max_length=16, null=True)),
        migrations.AddField("alternative", "position", models.PositiveSmallIntegerField(default=1)),
        migrations.AlterField("question", "has_multiple_answers", models.BooleanField(default=False)),
        migrations.RunPython(classify_questions, restore_multiple_flag),
    ]
