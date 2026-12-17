"""Backup and export page, the zip download and the date range book (Word, or a print page the browser saves as PDF)."""
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import backup, export, markdown
from . import entries as entry_svc
from .decorators import journal_required
from .textutil import word_count
from .views_common import parse_date, shell
from .views_settings import _settings_nav


def _private(response):
    response["Cache-Control"] = "no-store"
    return response


@journal_required
def export_page(request):
    count, chars = entry_svc.storage_figures(request.user)  # about one byte a character for English text
    return render(request, "journal/settings_export.html", shell(
        request, "", "Journal settings", jn_sub=_settings_nav("export"), row=request.journal, errors=[], backup=backup.status(request.user),
        version_count=count, version_kb=round(chars / 1024),
        backup_message=request.session.pop("journal_backup_message", ""), backup_ok=request.session.pop("journal_backup_ok", False)))


@journal_required
@require_POST
def export_zip(request):
    data = export.build_zip(request.user)
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="journal-%s.zip"' % timezone.localdate().isoformat()
    return _private(response)


@journal_required
@require_POST
def export_range(request):
    start, end = parse_date(request.POST.get("start")), parse_date(request.POST.get("end"))
    kind = request.POST.get("format", "docx")
    if (request.POST.get("start") and not start) or (request.POST.get("end") and not end) or (start and end and start > end) or kind not in ("docx", "print"):
        return render(request, "journal/settings_export.html", shell(
            request, "", "Journal settings", jn_sub=_settings_nav("export"), row=request.journal, backup=backup.status(request.user),
            version_count=entry_svc.storage_figures(request.user)[0], version_kb=round(entry_svc.storage_figures(request.user)[1] / 1024),
            errors=["Enter the dates as YYYY-MM-DD, with the first date not after the last."]), status=400)
    rows = export.range_entries(request.user, start, end)
    if kind == "docx":
        response = HttpResponse(export.build_docx(rows), content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        response["Content-Disposition"] = 'attachment; filename="journal-%s-to-%s.docx"' % ((start or "start"), (end or "end"))
        return _private(response)
    entries = [{"entry": e, "html": markdown.render(e.body), "tags": export.tag_names(e)} for e in rows]
    words = sum(word_count(e.body) for e in rows)
    return _private(render(request, "journal/print_range.html", shell(request, "", "Journal", entries=entries, start=start, end=end, words=words)))
