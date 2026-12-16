from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0003_opening_library")]

    operations = [
        migrations.AddField(model_name="journalsettings", name="last_backup_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="journalsettings", name="last_backup_error", field=models.CharField(blank=True, default="", max_length=300)),
        migrations.AddField(model_name="journalsettings", name="last_backup_notice_at", field=models.DateTimeField(blank=True, null=True)),
    ]
