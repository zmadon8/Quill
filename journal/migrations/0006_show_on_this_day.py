from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0005_plain_text")]

    operations = [
        migrations.AddField(model_name="journalsettings", name="show_on_this_day", field=models.BooleanField(default=True)),
    ]
