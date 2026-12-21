from django.db import migrations, models


class Migration(migrations.Migration):
    """Two owner switches: the passcode and lock (off: the journal opens without it) and the daily entries (off: only the Library is left)."""

    dependencies = [("journal", "0013_default_align")]

    operations = [
        migrations.AddField(model_name="journalsettings", name="passcode_enabled", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="journalsettings", name="entries_enabled", field=models.BooleanField(default=True)),
    ]
