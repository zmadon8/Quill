"""The "Download backup" button (POST only, the owner's own journal, sent only to the owner's own browser)."""
from django.http import HttpResponse
from django.views.decorators.http import require_POST

from . import backup
from .decorators import journal_required


@journal_required
@require_POST
def backup_download(request):
    raw, _ = backup.build_file(request.user)
    backup.mark_downloaded(request.user)
    response = HttpResponse(raw, content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="%s"' % backup.file_name()
    response["Cache-Control"] = "no-store"
    return response
