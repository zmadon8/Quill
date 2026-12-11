from django.db import migrations


def firm_name_into_blank_line1(apps, schema_editor):
    """Every matter with a blank Addressee line 1 gets its firm's name there, as a new matter from a firm's page does (D261)."""
    Matter = apps.get_model("fees", "Matter")
    for matter in Matter.objects.filter(addressee_line1__regex=r"^\s*$").select_related("firm").only("pk", "firm__name").iterator():
        Matter.objects.filter(pk=matter.pk).update(addressee_line1=matter.firm.name)


class Migration(migrations.Migration):
    """Owner round 2026-12: matters made from the New Memo picker (and older ones) could have no Addressee line 1, so their memos started
    with a blank addressee. They now hold the firm's name, to keep or change on the matter. Memos already saved are not changed."""

    dependencies = [("fees", "0032_periodadjustment_extra_recovered")]

    operations = [migrations.RunPython(firm_name_into_blank_line1, migrations.RunPython.noop)]
