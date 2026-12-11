from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0033_blank_addressee_takes_firm_name")]

    operations = [
        # Working Days (D262): the ticked days of a month, and whether today counts as elapsed.
        migrations.AddField(
            model_name="periodadjustment",
            name="working_dates",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="feessettings",
            name="working_today_elapsed",
            field=models.BooleanField(default=True),
        ),
    ]
