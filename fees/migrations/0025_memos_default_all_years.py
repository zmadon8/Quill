from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0024_hide_matter_name_fields")]

    operations = [
        migrations.AddField(model_name="feessettings", name="memos_default_all_years", field=models.BooleanField(default=False)),
    ]
