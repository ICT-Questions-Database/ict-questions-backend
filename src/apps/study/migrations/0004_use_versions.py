from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("study", "0003_share_snapshots")]
    operations = [
        migrations.AlterField(
            model_name="studyattempt", name="question_version",
            field=models.ForeignKey(on_delete=models.PROTECT, to="questions.questionversion"),
        ),
        migrations.RemoveField(model_name="studyattempt", name="snapshot"),
    ]
