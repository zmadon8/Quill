from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0025_memos_default_all_years")]

    operations = [
        migrations.AddField(
            model_name="feessettings",
            name="document_form_layout",
            field=models.BooleanField(default=False),
        ),
    ]
