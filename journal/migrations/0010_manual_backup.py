from django.db import migrations


class Migration(migrations.Migration):
    """The weekly emailed backup is gone. ``last_backup_at`` stays and now means "last downloaded"; the email status columns go."""

    dependencies = [("journal", "0009_focus_width")]

    operations = [
        migrations.RemoveField(model_name="journalsettings", name="last_backup_error"),
        migrations.RemoveField(model_name="journalsettings", name="last_backup_notice_at"),
    ]
