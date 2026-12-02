from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0026_document_form_layout")]

    operations = [
        # Settings > Memos: on/off switch for the "Custom" memo-number tick on the memo form.
        migrations.AddField(
            model_name="feessettings",
            name="custom_memo_number_enabled",
            field=models.BooleanField(default=True),
        ),
        # Settings > Display: per-profile rename of the header-bar labels
        # ({"feebook": "Payments", ...}); missing keys use the default names.
        migrations.AddField(
            model_name="feessettings",
            name="header_labels",
            field=models.JSONField(default=dict, blank=True),
        ),
    ]
