from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0023_addressee_firm_name_into_line1")]

    operations = [
        migrations.AddField(model_name="feessettings", name="hide_matter_name", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="feessettings", name="hide_matter_short_name", field=models.BooleanField(default=False)),
    ]
