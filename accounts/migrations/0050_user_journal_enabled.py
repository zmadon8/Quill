from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0049_user_subjects_crumb_opens_page"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="journal_enabled",
            field=models.BooleanField(default=False, verbose_name="Can use the Journal"),
        ),
    ]
