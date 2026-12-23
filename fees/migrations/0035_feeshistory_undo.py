from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0034_working_days_calendar")]

    operations = [
        # Undo from the History tab: the before-state of a memo or payment action, and when it was undone.
        migrations.AddField(
            model_name="feeshistory",
            name="undo_data",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="feeshistory",
            name="undone_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
