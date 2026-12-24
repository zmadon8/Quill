"""The Email Partner / Email Contact buttons on a memo (Settings > Email).

The site sends nothing. Each button is a ``mailto:`` link that opens the user's own mail program with the recipient, subject and
body filled in. With "Email draft and PDF" (``email_method`` = ``draft_pdf``) the button also downloads the memo's PDF first, for
the user to attach. This module works out which buttons a memo has and builds each link; the views, the memo page script and the
History line are elsewhere.

Tags in the Subject and Body (plain text replacement, nothing is evaluated): ``{nickname}`` (the person being emailed),
``{matter}`` and ``{memo_number}``. An unknown tag is left as typed.
"""
import re
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from fees.models import (
    DEFAULT_EMAIL_BODY,
    DEFAULT_EMAIL_SUBJECT,
    EMAIL_METHOD_DRAFT,
    EMAIL_METHOD_DRAFT_PDF,
    EMAIL_RECIPIENTS_BOTH,
    EMAIL_RECIPIENTS_CONTACT,
)

__all__ = [
    "mail_buttons",
    "METHODS",
    "RECIPIENT_MODES",
    "TAGS",
    "KINDS",
    "MAX_SUBJECT",
    "MAX_BODY",
    "MAX_NICKNAME",
    "unknown_tags",
    "fill_tags",
    "clean_email",
    "clean_nickname",
    "recipients",
    "build",
]

METHODS = ((EMAIL_METHOD_DRAFT, "Email draft only"), (EMAIL_METHOD_DRAFT_PDF, "Email draft and PDF"))
RECIPIENT_MODES = (
    (EMAIL_RECIPIENTS_BOTH, "Partner and Contact (each one that has an email address)"),
    (EMAIL_RECIPIENTS_CONTACT, "Contact only, when the matter has both a Partner and a Contact"),
)
#: The tags the Subject and Body may hold.
TAGS = ("nickname", "matter", "memo_number")
#: The two kinds of button, as used in addresses and History lines.
KINDS = ("partner", "contact")
LABELS = {"partner": "Email Partner", "contact": "Email Contact"}

MAX_SUBJECT = 200
#: Mail programs cut a ``mailto:`` link at about 2000 characters, so the body is kept well under that.
MAX_BODY = 1200
MAX_NICKNAME = 60

_TAG_RE = re.compile(r"\{(\w+)\}")


def unknown_tags(*texts):
    """The ``{tags}`` in ``texts`` that are not one of ``TAGS``, in the order first seen."""
    seen = []
    for text in texts:
        for name in _TAG_RE.findall(text or ""):
            if name not in TAGS and name not in seen:
                seen.append(name)
    return seen


def fill_tags(text, values):
    """``text`` with each known ``{tag}`` replaced by ``values[tag]``; anything else (including an unknown tag) stays as typed."""
    return _TAG_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in TAGS and m.group(1) in values else m.group(0), text or "")


def clean_email(raw, label="The email address"):
    """The trimmed email address, ``""`` when blank. Raises ``ValueError`` with a plain message when it is not an address."""
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        validate_email(text)
    except ValidationError as err:
        raise ValueError(f"{label} is not a valid email address.") from err
    return text


def clean_nickname(raw):
    """The nickname on one line (spaces folded), at most ``MAX_NICKNAME`` characters. Raises ``ValueError`` when longer."""
    text = " ".join((raw or "").split())
    if len(text) > MAX_NICKNAME:
        raise ValueError(f"A nickname must be at most {MAX_NICKNAME} characters.")
    return text


def _setting(config, name, default=""):
    """One setting from ``config``, which is a settings dict or a ``FeesSettings`` row."""
    if isinstance(config, dict):
        return config.get(name, default)
    return getattr(config, name, default)


def recipients(memo, config):
    """The buttons this memo has, in order: ``[{"kind", "label", "nickname", "email"}]``.

    ``memo`` is a ``fees.services.memos.get_memo`` dict; ``config`` is the settings dict or ``FeesSettings`` row. The partner has a button when the memo's
    partner has an email address; the contact when the matter has one. With ``email_recipients`` = Contact only, a matter that has
    a contact gets only that button (a matter with just a partner still gets the partner's).
    """
    found = []
    if (memo.get("group_email") or "").strip():
        found.append({"kind": "partner", "label": LABELS["partner"], "nickname": memo.get("group_nickname") or "", "email": memo["group_email"].strip()})
    if (memo.get("contact_email") or "").strip():
        found.append({"kind": "contact", "label": LABELS["contact"], "nickname": memo.get("contact_nickname") or "", "email": memo["contact_email"].strip()})
    if _setting(config, "email_recipients") == EMAIL_RECIPIENTS_CONTACT and any(r["kind"] == "contact" for r in found):
        found = [r for r in found if r["kind"] == "contact"]
    return found


def _line(text):
    """One line of text for the Subject: line breaks become spaces."""
    return " ".join((text or "").split())


def _encode(text):
    """Percent-encoding for a ``mailto:`` link: spaces as %20 (not +), line breaks as CRLF as mail programs expect."""
    return quote((text or "").replace("\r\n", "\n").replace("\n", "\r\n"), safe="")


def build(memo, recipient, config):
    """The Subject, Body and ``mailto:`` link of one button as ``{"subject", "body", "href"}``."""
    number = memo.get("memo_number")
    values = {
        "nickname": recipient["nickname"] or "",
        "matter": memo.get("matter_name") or "",
        "memo_number": number if number else "(draft)",
    }
    subject = _line(fill_tags(_setting(config, "email_subject", DEFAULT_EMAIL_SUBJECT), values))
    body = fill_tags(_setting(config, "email_body", DEFAULT_EMAIL_BODY), values)
    parts = []
    if subject:
        parts.append("subject=" + _encode(subject))
    if body:
        parts.append("body=" + _encode(body))
    href = "mailto:" + quote(recipient["email"], safe="@+") + ("?" + "&".join(parts) if parts else "")
    return {"subject": subject, "body": body, "href": href}


def mail_buttons(memo, config, pdf_available=False):
    """What a memo page shows: ``{"buttons": [...], "with_pdf": bool}``.

    Each button is ``{"kind", "label", "nickname", "email", "subject", "body", "href"}``. ``with_pdf`` is True when the setting is
    Email draft and PDF, the memo is not a draft (a draft has no PDF) and ``pdf_available`` (the user's PDF is on and connected).
    When the PDF is wanted but unavailable the draft still opens; the page script says so (see ``static/js/fees/memo-mail.js``).
    """
    buttons = [{**r, **build(memo, r, config)} for r in recipients(memo, config)]
    wants_pdf = _setting(config, "email_method", EMAIL_METHOD_DRAFT) == EMAIL_METHOD_DRAFT_PDF and not memo.get("is_draft")
    return {"buttons": buttons, "with_pdf": wants_pdf and pdf_available, "pdf_wanted": wants_pdf, "pdf_missing": wants_pdf and not pdf_available}
