"""Content-Security-Policy: scripts run only from this site's own files.

Every page is sent ``Content-Security-Policy`` (enforced) by default: if a page ever put someone's text on the page unescaped,
the browser would refuse to run it as a script. The templates carry no inline <script> and no on...= handlers (behaviours set
by data- attributes are in static/js/behaviours.js), so nothing of the site's own is blocked. Styles keep ``'unsafe-inline'``:
scripts are what a policy protects, and the pages carry inline style attributes for bar heights and widths.

Browsers still send a report for anything blocked, logged as one "CSP report" line.

``CSP_ENFORCE=0`` sends the same policy as ``Content-Security-Policy-Report-Only`` instead (nothing blocked, reports only),
and ``CSP_REPORT_ONLY=0`` switches the header off entirely. Downloads (``Content-Disposition: attachment``, such as the
Offline copy) are left alone: a saved file is opened from disk, where this header does not apply.
"""
import json
import logging
import re
import time
from urllib.parse import urlsplit

from django.core.cache import cache
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger("csp")

REPORT_PATH = "/csp-report/"
ENFORCED_HEADER = "Content-Security-Policy"
REPORT_ONLY_HEADER = "Content-Security-Policy-Report-Only"
#: The header name in use (settings.CSP_ENFORCE).
HEADER = ENFORCED_HEADER
POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    f"report-uri {REPORT_PATH}",
])

MAX_REPORT_BYTES = 8 * 1024
MAX_REPORTS_PER_MINUTE = 60  # per server process; more are dropped, so a broken page cannot flood the log


def header_name():
    from django.conf import settings
    return ENFORCED_HEADER if getattr(settings, "CSP_ENFORCE", True) else REPORT_ONLY_HEADER


class CspMiddleware:
    """Adds the policy to every HTML page (not to downloads)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        content_type = (response.get("Content-Type", "") or "").split(";")[0].strip().lower()
        attachment = (response.get("Content-Disposition", "") or "").lower().startswith("attachment")
        name = header_name()
        if content_type == "text/html" and not attachment and ENFORCED_HEADER not in response and REPORT_ONLY_HEADER not in response:
            response[name] = POLICY
        return response


#: The old name, kept so a settings file that names it still loads.
CspReportOnlyMiddleware = CspMiddleware


def _clean(value, limit=200):
    """A report field as short, one-line text. A page address loses its query and fragment, and a secret Offline link its token."""
    text = str(value or "")[:500]
    if text.startswith(("http://", "https://")):
        parts = urlsplit(text)
        text = f"{parts.scheme}://{parts.netloc}{parts.path}"
    text = re.sub(r"(/offline/)[^/\s]+", r"\1<token>", text)
    return " ".join(text.split())[:limit]


@csrf_exempt
@require_POST
def report(request):
    """Receives a browser's policy report and logs one line. Public on purpose (the browser sends no login)."""
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > MAX_REPORT_BYTES:
        return HttpResponse(status=413)
    minute = "csp-reports-" + str(int(time.time() // 60))
    cache.add(minute, 0, 120)
    try:
        if cache.incr(minute) > MAX_REPORTS_PER_MINUTE:
            return HttpResponse(status=204)
    except ValueError:  # the counter expired between the two calls
        pass
    try:
        body = json.loads(request.body[:MAX_REPORT_BYTES].decode("utf-8", "replace"))
        data = body.get("csp-report") if isinstance(body, dict) else None
    except ValueError:
        data = None
    if isinstance(data, dict):
        logger.warning(
            "CSP report: %s blocked=%s page=%s source=%s:%s",
            _clean(data.get("effective-directive") or data.get("violated-directive"), 60),
            _clean(data.get("blocked-uri"), 120),
            _clean(data.get("document-uri")),
            _clean(data.get("source-file")),
            _clean(data.get("line-number"), 10),
        )
    return HttpResponse(status=204)
