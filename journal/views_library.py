"""Library screens: folders, items list with preview, item editor, versions, Bin confirmation and the Library switches.

Everything is behind ``library_required`` (journal unlock, then Library switched on), so a switched-off Library answers 404 everywhere.
"""
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import date as date_filter
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import entries as entry_svc
from . import library, markdown, search
from . import tags as tag_service
from .decorators import journal_required, library_required
from .textutil import fold, plain, word_count
from .views_common import conflict_response, parse_base, shell
from .views_settings import _settings_nav
from .views_entries import _json


def _scope(request):
    return library.tag_scope(request.journal)


def _folder_param(request):
    """The folder asked for in the address: ``("all"|"pinned"|"folder", folder or None)``."""
    raw = request.GET.get("folder") or "all"
    if raw == "pinned":
        return "pinned", None
    if raw.isdigit():
        return "folder", library.get_folder(request.user, int(raw))
    return "all", None


def _tree_rows(nodes, depth=0, out=None):
    out = [] if out is None else out
    for node in nodes:
        out.append({**node, "depth": depth})
        _tree_rows(node["children"], depth + 1, out)
    return out


@library_required
def library_view(request):
    user = request.user
    kind, folder = _folder_param(request)
    q = (request.GET.get("q") or "").strip()
    location = (request.GET.get("location") or "").strip()
    sort = request.GET.get("sort") if request.GET.get("sort") in dict(library.SORTS) else library.SORT_TITLE
    scope = _scope(request)
    hits = library.search_items(user, scope, query=q, location=location, folder=folder, pinned_only=(kind == "pinned"), sort=sort)
    for h in hits:
        h.line_html = markdown.mark_text(h.line, search.words(q))
    everything = library.search_items(user, scope)
    chosen = None
    sel = request.GET.get("sel") or ""
    if sel.isdigit():
        chosen = next((h for h in everything if h.item.pk == int(sel)), None)
    if chosen is None and hits:
        chosen = hits[0]
    total, pinned = library.counts(user)
    tree = library.tree(user)
    locations = sorted({h.item.location for h in everything if h.item.location}, key=fold)
    context = shell(
        request, "library", "Library", tree=_tree_rows(tree), kind=kind, folder=folder, hits=hits, chosen=chosen, q=q, location=location, sort=sort,
        sorts=library.SORTS, total=total, pinned=pinned, locations=locations,
        crumb=library.folder_path(folder) if folder else ("Pinned" if kind == "pinned" else "All items"),
        chosen_html=markdown.render(chosen.item.body) if chosen else "",
        # The Copy button's rich text (fixed inline styles, so colours, tables and the rest survive pasting into Word or an email) and plain text.
        copy_html=markdown.render(chosen.item.body, copy=True) if chosen else "",
        copy_text=((chosen.item.title + "\n\n" if chosen.item.title else "") + plain(chosen.item.body).strip()) if chosen else "",
        chosen_path=chosen.path if chosen else "", version_count=chosen.item.versions.count() if chosen else 0,
        folder_param=(folder.pk if folder else kind),
    )
    return render(request, "journal/library.html", context)


@library_required
@require_POST
def folder_new(request):
    parent = None
    if request.POST.get("parent", "").isdigit():
        parent = library.get_folder(request.user, int(request.POST["parent"]))
    try:
        made = library.create_folder(request.user, request.POST.get("name", ""), parent)
    except library.LibraryError as err:
        messages.error(request, str(err))
        return redirect("journal_library")
    return redirect(f"{reverse('journal_library')}?folder={made.pk}")


@library_required
@require_POST
def folder_rename(request, pk):
    folder = library.get_folder(request.user, pk)
    try:
        library.rename_folder(folder, request.POST.get("name", ""))
    except library.LibraryError as err:
        messages.error(request, str(err))
    return redirect(f"{reverse('journal_library')}?folder={folder.pk}")


@library_required
@require_POST
def folder_move(request, pk):
    folder = library.get_folder(request.user, pk)
    parent = library.get_folder(request.user, request.POST["parent"]) if request.POST.get("parent", "").isdigit() else None
    try:
        library.move_folder(folder, parent)
    except library.LibraryError as err:
        messages.error(request, str(err))
    return redirect(f"{reverse('journal_library')}?folder={folder.pk}")


@library_required
def folder_delete(request, pk):
    folder = library.get_folder(request.user, pk)
    items, sub = library.folder_contents(request.user, folder)
    if request.method == "POST":
        library.delete_folder(folder)
        messages.success(request, "Folder deleted. Its items are in the Bin for 30 days." if items else "Folder deleted.")
        return redirect("journal_library")
    return render(request, "journal/library_folder_delete.html", shell(
        request, "library", "Delete folder", folder=folder, item_count=len(items), sub_count=sub, days=entry_svc.BIN_DAYS))


def _editor(request, item, folder=None):
    user = request.user
    scope = _scope(request)
    read_only = bool(item is not None and request.journal.open_older_read_only)
    context = shell(
        request, "library", "Library item", item=item, read_only=read_only, read_html=markdown.render(item.body) if read_only else "",
        folders=library.flat_folders(user), folder_id=(item.folder_id if item else (folder.pk if folder else None)),
        crumb=library.folder_path(item.folder if item and item.folder_id else folder),
        tag_names=tag_service.names_for_item(item, scope) if item else [], words=word_count(item.body) if item else 0,
        body_html=markdown.render(item.body) if item else "",
        changed_ms=int(item.changed_at.timestamp() * 1000) if item else 0, version_count=item.versions.count() if item else 0,
        default_align=request.journal.default_align if item is None else "",
        draft_key=("item:%s" % item.pk) if item else ("newitem:%s" % (folder.pk if folder else "top")),
    )
    return render(request, "journal/library_item.html", context)


@library_required
def item_view(request, pk):
    return _editor(request, library.get_item(request.user, pk))


@library_required
def item_new(request):
    folder = library.get_folder(request.user, int(request.GET["folder"])) if request.GET.get("folder", "").isdigit() else None
    return _editor(request, None, folder)


@library_required(api=True)
@require_POST
def autosave(request):
    data = _json(request)
    if data is None:
        return JsonResponse({"error": "Bad request"}, status=400)
    item = library.get_item(request.user, data["id"]) if data.get("id") else None
    base, base_ok = parse_base(data)
    if not base_ok:
        return JsonResponse({"error": "Bad request"}, status=400)
    names = data.get("tags")
    if names is not None and not (isinstance(names, list) and all(isinstance(n, str) for n in names)):
        return JsonResponse({"error": "Bad tags"}, status=400)
    payload = {"title": str(data.get("title") or ""), "body": str(data.get("body") or ""), "location": str(data.get("location") or ""), "tags": names}
    if "folder" in data:
        payload["folder"] = str(data.get("folder") or "")
    if "pinned" in data:
        payload["pinned"] = bool(data.get("pinned"))
    try:
        saved, created = library.save_item(request.user, payload, item=item, scope=_scope(request), base_ms=base)
    except entry_svc.Conflict as conflict:
        return conflict_response(conflict.entry)
    return JsonResponse({
        "id": saved.pk, "created": created, "url": reverse("journal_library_item", args=[saved.pk]),
        "saved_at": timezone.localtime(saved.changed_at).strftime("%-I:%M %p").lower(), "changed_ms": entry_svc.changed_ms(saved),
    })


@library_required(api=True)
@require_POST
def render_html(request):
    """The rich-text form of the text in the editor, for the Copy button: ``{html, text}``. Nothing is stored."""
    data = _json(request)
    if data is None:
        return JsonResponse({"error": "Bad request"}, status=400)
    body = str(data.get("body") or "")[:entry_svc.MAX_BODY]
    title = str(data.get("title") or "")[:entry_svc.MAX_TITLE]
    return JsonResponse({"html": markdown.render(body, copy=True), "text": (title + "\n\n" if title else "") + plain(body).strip()})


@library_required
@require_POST
def item_pin(request, pk):
    item = library.get_item(request.user, pk)
    library.set_pinned(item, not item.pinned)
    return redirect(f"{reverse('journal_library')}?sel={item.pk}" + (f"&folder={item.folder_id}" if item.folder_id else ""))


@library_required
def item_bin(request, pk):
    item = library.get_item(request.user, pk)
    if request.method == "POST":
        library.move_to_bin(item)
        return redirect("journal_bin")
    return render(request, "journal/library_bin_confirm.html", shell(request, "library", "Move to Bin", item=item))


@library_required
def item_versions(request, pk):
    item = library.get_item(request.user, pk)
    items = entry_svc.versions(item)
    chosen = None
    if request.GET.get("v"):
        chosen = next((v for v in items if str(v.pk) == request.GET["v"]), None)
        if chosen is None:
            raise Http404("No such version")
    chosen = chosen or (items[0] if items else None)
    context = shell(
        request, "library", "Version history", item=item, versions=items, chosen=chosen, is_latest=(chosen is not None and items and chosen.pk == items[0].pk),
        html=markdown.render(chosen.body) if chosen else "",
    )
    return render(request, "journal/library_versions.html", context)


@library_required
@require_POST
def item_version_restore(request, pk, version_pk):
    item = library.get_item(request.user, pk)
    version = get_object_or_404(item.versions, pk=version_pk)
    entry_svc.restore_version(item, version)
    return redirect("journal_library_item", pk=item.pk)


@library_required
def item_version_delete(request, pk, version_pk):
    """Delete one old version of a Library item (never the current text). GET asks first; POST deletes."""
    item = library.get_item(request.user, pk)
    version = get_object_or_404(item.versions, pk=version_pk)
    back = reverse("journal_library_versions", args=[item.pk])
    if request.method == "POST":
        entry_svc.delete_version(item, version)
        messages.success(request, "Version deleted.")
        return redirect(back)
    if version.pk == entry_svc.versions(item)[0].pk:
        raise Http404("No such version")
    return render(request, "journal/versions_confirm.html", shell(
        request, "library", "Delete this version?", back=back, heading="Delete this version?", count=1, label="Delete version", hidden={},
        text="Saved %s. The current text is not touched." % date_filter(timezone.localtime(version.saved_at), "j M Y, g:i a"),
        action=reverse("journal_library_version_delete", args=[item.pk, version.pk])))


@library_required
def item_versions_delete_older(request, pk):
    """Delete the versions older than 30 days, 90 days or a year, or all but the current one. GET shows the count; POST deletes."""
    item = library.get_item(request.user, pk)
    choice = request.POST.get("older") or request.GET.get("older", "")
    qs = entry_svc.older_versions(item, choice)  # a bad choice is a 404
    back = reverse("journal_library_versions", args=[item.pk])
    if request.method == "POST":
        count = entry_svc.delete_older(item, choice)
        messages.success(request, "%d version%s deleted." % (count, "" if count == 1 else "s"))
        return redirect(back)
    return render(request, "journal/versions_confirm.html", shell(
        request, "library", "Delete old versions?", back=back, heading="Delete old versions?", text=entry_svc.older_text(choice), count=qs.count(),
        label="Delete versions", hidden={"older": choice}, action=reverse("journal_library_versions_delete_older", args=[item.pk])))


@library_required(api=True)
@require_GET
def suggest_tags(request):
    prefix = fold(request.GET.get("q", ""))
    names = sorted((t.name for t in tag_service.owner_tags(request.user, _scope(request)) if prefix in fold(t.name)), key=fold)
    return JsonResponse({"tags": names[:12]})


@journal_required
def settings_library(request):
    """The two Library switches. (The wider Settings screen is built in a later step and posts to this same address.)"""
    row = request.journal
    if request.method == "POST":
        if request.POST.get("library_enabled") != "1" and not row.entries_enabled:
            messages.error(request, "Turn the entries on first. The journal needs the entries or the Library.")
            return redirect("journal_settings_library")
        library.set_options(row, request.POST.get("library_enabled") == "1", request.POST.get("library_tags_shared") == "1")
        messages.success(request, "Saved.")
        return redirect("journal_settings_library")
    return render(request, "journal/settings_library.html", shell(request, "", "Journal settings", jn_sub=_settings_nav("library"), row=row))
