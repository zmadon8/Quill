from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0006_show_on_this_day")]

    operations = [
        migrations.AddField(model_name="journalsettings", name="open_older_read_only", field=models.BooleanField(default=True)),
    ]
