from django.db import migrations, models


class Migration(migrations.Migration):
    """The text the Calendar shows for an entry without a title (blank: nothing)."""

    dependencies = [("journal", "0010_manual_backup")]

    operations = [
        migrations.AddField(
            model_name="journalsettings",
            name="calendar_untitled_text",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
    ]
