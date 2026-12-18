from django.db import migrations, models


class Migration(migrations.Migration):
    """The owner's choice of how new entries and Library items start: left aligned or justified."""

    dependencies = [("journal", "0012_opening_today_focus")]

    operations = [
        migrations.AddField(
            model_name="journalsettings",
            name="default_align",
            field=models.CharField(choices=[("left", "Left aligned"), ("justify", "Justified")], default="left", max_length=7),
        ),
    ]
