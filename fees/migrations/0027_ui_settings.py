from django.db import migrations, models


def _default_header_labels():
    return {}


class Migration(migrations.Migration):
    dependencies = [("fees", "0026_document_form_layout")]

    operations = [
        # Settings > Display: show/hide page-name title below the header bar
        migrations.AddField(
            model_name="feessettings",
            name="show_page_title",
            field=models.BooleanField(default=False),
        ),
        # Settings > Memos: show/hide the "Enter custom amounts" checkbox on memos
        migrations.AddField(
            model_name="feessettings",
            name="custom_memo_enabled",
            field=models.BooleanField(default=True),
        ),
        # Settings > Display: per-profile rename of the nav / page header labels
        # Stored as {"memos": "Bills", "feebook": "Payments", ...}; missing keys use the defaults.
        migrations.AddField(
            model_name="feessettings",
            name="header_labels",
            field=models.JSONField(default=dict, blank=True),
        ),
    ]
