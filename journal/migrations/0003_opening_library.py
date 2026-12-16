from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journal", "0002_library")]

    operations = [
        migrations.AlterField(
            model_name="journalsettings",
            name="opening_screen",
            field=models.CharField(choices=[("today", "Today"), ("timeline", "Timeline"), ("calendar", "Calendar"), ("library", "Library")], default="today", max_length=10),
        ),
    ]
