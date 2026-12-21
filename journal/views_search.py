"""Global Search: the owner's journal entries and, while the Library is on, Library items, each labelled."""
from django.shortcuts import render

from . import library, markdown, search
from . import tags as tag_service
from .decorators import journal_required
from .models import SCOPE_JOURNAL, Tag
from .views_common import parse_date, shell


@journal_required
def search_view(request):
    user = request.user
    q = (request.GET.get("q") or "").strip()
    location = (request.GET.get("location") or "").strip()
    date_from, date_to = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))
    tag_id = request.GET.get("tag") or ""
    tag = Tag.objects.filter(pk=int(tag_id), owner=user, scope=SCOPE_JOURNAL).first() if tag_id.isdigit() else None
    asked = bool(q or location or date_from or date_to or tag)
    results = []
    if asked:
        words = search.words(q)
        if request.journal.entries_enabled:
            for hit in search.run(user, q, tag=tag, location=location, date_from=date_from, date_to=date_to):
                hit.line_html = markdown.mark_text(hit.line, words)
                hit.label = "Journal"
                results.append(hit)
        # Library items have no dates, so a date range leaves them out. A chosen tag matches a Library tag of the same name.
        if request.journal.library_enabled and not (date_from or date_to):
            for hit in library.search_items(user, library.tag_scope(request.journal), query=q, location=location, tag_name=tag.name if tag else ""):
                hit.line_html = markdown.mark_text(hit.line, words)
                hit.label = "Library"
                results.append(hit)
    context = shell(
        request, "", "Search", q=q, location=location, date_from=request.GET.get("from", ""), date_to=request.GET.get("to", ""), tag=tag,
        all_tags=[t for t, _n in tag_service.with_counts(user)], results=results, asked=asked, library_on=request.journal.library_enabled,
        entries_on=request.journal.entries_enabled,
    )
    return render(request, "journal/search.html", context)
