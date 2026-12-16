from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0030_user_investments_period"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="journal_enabled",
            field=models.BooleanField(default=False, verbose_name="Can use the Journal"),
        ),
    ]
