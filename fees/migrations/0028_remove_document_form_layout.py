from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("fees", "0027_custom_number_and_header_labels")]

    operations = [
        migrations.RemoveField(
            model_name="feessettings",
            name="document_form_layout",
        ),
    ]
