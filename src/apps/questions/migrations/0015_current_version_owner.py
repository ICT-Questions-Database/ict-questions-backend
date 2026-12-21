from django.db import migrations


def enforce_owner(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("""
            CREATE FUNCTION check_current_version_owner() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM questions_questionversion
                    WHERE id = NEW.current_version_id AND question_id = NEW.id
                ) THEN
                    RAISE EXCEPTION 'Version belongs to a different question' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END;
            $$;
            CREATE TRIGGER current_version_owner
            BEFORE INSERT OR UPDATE OF current_version_id ON questions
            FOR EACH ROW WHEN (NEW.current_version_id IS NOT NULL)
            EXECUTE FUNCTION check_current_version_owner();
        """)


def remove_check(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("""
            DROP TRIGGER current_version_owner ON questions;
            DROP FUNCTION check_current_version_owner();
        """)


class Migration(migrations.Migration):
    dependencies = [("questions", "0014_backfill_versions")]
    operations = [migrations.RunPython(enforce_owner, remove_check)]
