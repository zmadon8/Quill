# Journal: notes for the owner

## WARNING: Weekly emailed backup

You asked for a weekly encrypted backup of the journal, emailed to your own address, and a Back Up Now button. This is the costly part of the Journal, so it was built separately (one change that can be removed on its own) and you should know what it brings before you switch it on.

**What it adds**

* **A new scheduled step.** The nightly job on Render now also runs `send_journal_backups`. It sends at most once a week per journal. It cannot stop the other nightly tasks: any problem is written down and tried again the next night.
* **Email must work.** The server needs the email settings (`EMAIL_HOST` and the rest, docs/EMAIL.md) and your account needs an email address. Without them nothing is sent, and Settings says so.
* **The file grows as you write.** The backup holds every entry, every earlier version of every entry, and the Library. Over the years it gets large. Above 15 MB it is no longer attached (mail providers refuse big attachments). You then get a short notice each week and must use **Export everything** instead. Past that point the weekly backup is no longer a backup.
* **Failures.** If a send fails, the reason is shown on Journal > Settings > Backup and export and the next night tries again. Nothing warns you outside that screen, so look at it now and then.
* **The key.** The file is encrypted with `JOURNAL_ENCRYPTION_KEY`. Without that key the file cannot be read by anyone. Keep a copy of the key outside Render and outside GitHub (docs/MAINTENANCE.md, section 13a). If you change the key, put the old one in `JOURNAL_ENCRYPTION_KEY_OLD` so older files still open.
* **Your email provider holds a copy.** The attachment is encrypted, so the provider cannot read it, but an encrypted copy of your whole journal sits in your mailbox and on the provider's servers until you delete it. The email says only how many entries there are.
* **Reading a backup is a technician's job.** It needs a server shell: `python manage.py journal_restore_backup FILE --list`, `--output`, or `--restore --user NAME` (into an empty journal only). Export everything is the version you can read with no program at all.

**To turn it off:** remove `python manage.py send_journal_backups ...` from the cron `startCommand` in `render.yaml`, or revert the commit "feat: Journal weekly emailed backup".
