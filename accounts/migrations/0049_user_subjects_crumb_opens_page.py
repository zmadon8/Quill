from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0048_alter_user_word_button_long"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="subjects_crumb_opens_page",
            field=models.BooleanField(default=False, verbose_name="Subjects in the path opens the Subjects page"),
        ),
    ]
