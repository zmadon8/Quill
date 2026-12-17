from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0008_thin_versions")]

    operations = [
        migrations.AddField(
            model_name="journalsettings", name="focus_width",
            field=models.CharField(choices=[("full", "Full width (same as the editor)"), ("narrow", "Narrow column (48rem, centred)")], default="full", max_length=6)),
    ]
