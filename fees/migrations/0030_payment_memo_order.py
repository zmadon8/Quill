from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0029_feeshistory_changes")]

    operations = [
        # Settings > Payments: the order of the memo drop-down on the payment form, "newest" or "oldest" Memo No. first.
        migrations.AddField(
            model_name="feessettings",
            name="payment_memo_order",
            field=models.CharField(default="newest", max_length=10),
        ),
    ]
