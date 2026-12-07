import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0030_payment_memo_order")]

    operations = [
        # Settings > Payments: the bank account and Mode a new payment starts with (blank / none by default).
        migrations.AddField(
            model_name="feessettings",
            name="default_bank_account",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="fees.bankaccount"
            ),
        ),
        migrations.AddField(
            model_name="feessettings",
            name="default_payment_mode",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
    ]
