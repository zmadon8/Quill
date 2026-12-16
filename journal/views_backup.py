"""The "Back up now" button (POST only, the owner's own journal, sent to the owner's own email address)."""
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import backup
from .decorators import journal_required


@journal_required
@require_POST
def backup_now(request):
    ok, message = backup.send_backup(request.journal)
    request.session["journal_backup_message"] = message
    request.session["journal_backup_ok"] = ok
    return redirect("journal_settings_export")
