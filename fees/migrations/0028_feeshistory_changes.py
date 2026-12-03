from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0027_custom_number_and_header_labels")]

    operations = [
        # History tab: the labelled old and new values of an edit, [[label, old, new], ...] (D247).
        migrations.AddField(
            model_name="feeshistory",
            name="changes",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
