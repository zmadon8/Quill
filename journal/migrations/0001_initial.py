from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

import journal.fields


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="JournalSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("opening_screen", models.CharField(choices=[("today", "Today"), ("timeline", "Timeline"), ("calendar", "Calendar")], default="today", max_length=10)),
                ("lock_timeout_minutes", models.PositiveSmallIntegerField(default=10)),
                ("library_enabled", models.BooleanField(default=True)),
                ("library_tags_shared", models.BooleanField(default=False)),
                ("passcode_hash", models.CharField(blank=True, default="", max_length=255)),
                ("failed_attempts", models.PositiveSmallIntegerField(default=0)),
                ("locked_until", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="journal_settings", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Tag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scope", models.CharField(default="journal", max_length=10)),
                ("name", journal.fields.EncryptedTextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Entry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entry_date", models.DateField()),
                ("sequence", models.PositiveSmallIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("changed_at", models.DateTimeField()),
                ("title", journal.fields.EncryptedTextField(blank=True, default="")),
                ("body", journal.fields.EncryptedTextField(blank=True, default="")),
                ("location", journal.fields.EncryptedTextField(blank=True, default="")),
                ("in_bin", models.BooleanField(default=False)),
                ("binned_at", models.DateTimeField(blank=True, null=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-entry_date", "sequence"]},
        ),
        migrations.CreateModel(
            name="EntryTag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="journal.entry")),
                ("tag", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="journal.tag")),
            ],
        ),
        migrations.AddField(
            model_name="entry",
            name="tags",
            field=models.ManyToManyField(related_name="entries", through="journal.EntryTag", to="journal.tag"),
        ),
        migrations.CreateModel(
            name="EntryVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("saved_at", models.DateTimeField()),
                ("title", journal.fields.EncryptedTextField(blank=True, default="")),
                ("body", journal.fields.EncryptedTextField(blank=True, default="")),
                ("frozen", models.BooleanField(default=False)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="journal.entry")),
            ],
            options={"ordering": ["-saved_at", "-id"]},
        ),
        migrations.AddIndex(
            model_name="tag",
            index=models.Index(fields=["owner", "scope"], name="journal_tag_owner_scope"),
        ),
        migrations.AddConstraint(
            model_name="entry",
            constraint=models.UniqueConstraint(fields=("owner", "entry_date", "sequence"), name="journal_entry_one_per_slot"),
        ),
        migrations.AddIndex(
            model_name="entry",
            index=models.Index(fields=["owner", "entry_date"], name="journal_entry_owner_date"),
        ),
        migrations.AddIndex(
            model_name="entry",
            index=models.Index(fields=["owner", "in_bin"], name="journal_entry_owner_bin"),
        ),
        migrations.AddConstraint(
            model_name="entrytag",
            constraint=models.UniqueConstraint(fields=("entry", "tag"), name="journal_entrytag_unique"),
        ),
        migrations.AddIndex(
            model_name="entryversion",
            index=models.Index(fields=["entry", "saved_at"], name="journal_version_entry_saved"),
        ),
    ]
