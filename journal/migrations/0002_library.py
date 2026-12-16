from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

import journal.fields


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("journal", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="LibraryFolder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", journal.fields.EncryptedTextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="children", to="journal.libraryfolder")),
            ],
        ),
        migrations.CreateModel(
            name="LibraryItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("had_folder", models.BooleanField(default=False)),
                ("title", journal.fields.EncryptedTextField(blank=True, default="")),
                ("body", journal.fields.EncryptedTextField(blank=True, default="")),
                ("location", journal.fields.EncryptedTextField(blank=True, default="")),
                ("pinned", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField()),
                ("changed_at", models.DateTimeField()),
                ("in_bin", models.BooleanField(default=False)),
                ("binned_at", models.DateTimeField(blank=True, null=True)),
                ("folder", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="items", to="journal.libraryfolder")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="ItemTag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="journal.libraryitem")),
                ("tag", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="journal.tag")),
            ],
        ),
        migrations.AddField(
            model_name="libraryitem",
            name="tags",
            field=models.ManyToManyField(related_name="items", through="journal.ItemTag", to="journal.tag"),
        ),
        migrations.AlterField(
            model_name="entryversion",
            name="entry",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="journal.entry"),
        ),
        migrations.AddField(
            model_name="entryversion",
            name="item",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="journal.libraryitem"),
        ),
        migrations.AddIndex(
            model_name="libraryitem",
            index=models.Index(fields=["owner", "in_bin"], name="journal_item_owner_bin"),
        ),
        migrations.AddConstraint(
            model_name="itemtag",
            constraint=models.UniqueConstraint(fields=("item", "tag"), name="journal_itemtag_unique"),
        ),
        migrations.AddIndex(
            model_name="entryversion",
            index=models.Index(fields=["item", "saved_at"], name="journal_version_item_saved"),
        ),
    ]
