from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0035_feeshistory_undo")]

    operations = [
        # Email Partner / Email Contact on a memo (Settings > Email). All new columns have defaults, so existing rows are unchanged.
        migrations.AddField(model_name="group", name="nickname", field=models.CharField(blank=True, default="", max_length=60)),
        migrations.AddField(model_name="group", name="email", field=models.EmailField(blank=True, default="", max_length=254)),
        migrations.AddField(model_name="matter", name="contact_nickname", field=models.CharField(blank=True, default="", max_length=60)),
        migrations.AddField(model_name="matter", name="contact_email", field=models.EmailField(blank=True, default="", max_length=254)),
        migrations.AddField(model_name="feessettings", name="email_method", field=models.CharField(default="draft", max_length=10)),
        migrations.AddField(model_name="feessettings", name="email_recipients", field=models.CharField(default="both", max_length=10)),
        migrations.AddField(
            model_name="feessettings",
            name="email_subject",
            field=models.CharField(blank=True, default="Memo {memo_number}: {matter}", max_length=200),
        ),
        migrations.AddField(
            model_name="feessettings",
            name="email_body",
            field=models.TextField(blank=True, default="Dear {nickname},\n\nPlease find the memo for {matter} attached.\n\nRegards"),
        ),
    ]
