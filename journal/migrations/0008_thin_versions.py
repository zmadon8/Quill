from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0007_open_older_read_only")]

    operations = [
        migrations.AddField(model_name="journalsettings", name="thin_versions", field=models.BooleanField(default=True)),
    ]
