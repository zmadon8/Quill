from django.db import migrations, models


class Migration(migrations.Migration):
    """A new opening screen choice: Today, in Focus mode."""

    dependencies = [("journal", "0011_calendar_untitled_text")]

    operations = [
        migrations.AlterField(
            model_name="journalsettings",
            name="opening_screen",
            field=models.CharField(
                choices=[("today", "Today"), ("todayfocus", "Today, in Focus mode"), ("timeline", "Timeline"), ("calendar", "Calendar"), ("library", "Library")],
                default="today", max_length=10),
        ),
    ]
