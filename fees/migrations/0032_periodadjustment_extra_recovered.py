from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fees", "0031_default_bank_and_mode")]

    operations = [
        # Edit Statistics: an amount added to the month's Amount Recovered (D258).
        migrations.AddField(
            model_name="periodadjustment",
            name="extra_recovered",
            field=models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=14),
        ),
    ]
