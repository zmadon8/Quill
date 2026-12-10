"""The Word placeholder map and the accepted tag set (design 8.2, B 7.1).

``build_placeholder_map(memo, settings)`` is a straight port of ``buildBaseMap`` plus
``withShortAliases`` from ``exportService.ts``. ``memo`` is the dict ``memos.get_memo`` returns (snake
case keys, ``Decimal`` money). Every long tag (``LINE_16_NUM_APPEARANCES``) is also exposed under its
short alias (``L16``), and each section flag (``SHOW_APPEARANCES``) under ``IF_APP`` and so on.

The map also carries the five memo-constant text tags taken from the ``FeesSettings`` memo defaults
(R-SET-7): ``MEMO_NAME``/``M1``, ``MEMO_DESIGNATION``/``M2``, ``MEMO_ADDRESS``/``M3``,
``MEMO_BANK_DETAILS``/``M4``, ``MEMO_PAN``/``M5``. The signature tag ``MEMO_SIGNATURE``/``MSIG`` is in
the map with an empty string and in the accepted tag set so upload validation lets it through; the real
work (an inline picture) is done by ``fees.exports.word`` (design 8.4).

Payment data is never in the map, and neither are the internal lines 3, 4 and 25 to 30.

The flag and count rules use ``memo_fees`` helpers where totals are needed; this module only reads the
values ``get_memo`` has already resolved.
"""

import re
from collections.abc import Mapping

from fees.services.fees_in_words import fees_in_words
from fees.services.money import format_currency, format_date_unpadded

#: Section flag, long name to short alias (``FLAG_ALIASES`` in ``templateTags.mjs``).
FLAG_ALIASES = {
    "SHOW_APPEARANCES": "IF_APP",
    "SHOW_CONFERENCES": "IF_CONF",
    "SHOW_MISC": "IF_MISC",
    "SHOW_PLAINTIFF": "IF_PL",
    "SHOW_DEFENDANT": "IF_DEF",
    "SHOW_PLAINTIFF_TYPE": "IF_PL_TYPE",
    "SHOW_DEFENDANT_TYPE": "IF_DEF_TYPE",
    "SHOW_CLIENT": "IF_CLIENT",
}

#: Memo-constant text tags: long name, short name, ``FeesSettings`` field.
MEMO_TAGS = (
    ("MEMO_NAME", "M1", "memo_default_name"),
    ("MEMO_DESIGNATION", "M2", "memo_default_designation"),
    ("MEMO_ADDRESS", "M3", "memo_default_address"),
    ("MEMO_BANK_DETAILS", "M4", "memo_default_bank_details"),
    ("MEMO_PAN", "M5", "memo_default_pan"),
)

#: The signature tag, long and short (design 8.4). Not a text substitution.
SIGNATURE_TAGS = ("MEMO_SIGNATURE", "MSIG")

#: Every long line tag the map carries (lines 3, 4 and 25 to 30 are internal and excluded).
LINE_TAGS = (
    "LINE_1_DATE",
    "LINE_2_MEMO_NUMBER",
    "LINE_5_ADDRESSEE_1",
    "LINE_6_ADDRESSEE_2",
    "LINE_7_MATTER_NAME",
    "LINE_8_COURT_NAME",
    "LINE_9_ADD_LEFT",
    "LINE_10_ADD_RIGHT",
    "LINE_11_PLAINTIFF",
    "LINE_12_PLAINTIFF_TYPE",
    "LINE_13_DEFENDANT",
    "LINE_14_DEFENDANT_TYPE",
    "LINE_15_CLIENT",
    "LINE_15A_CLIENT_NAME",
    "LINE_16_NUM_APPEARANCES",
    "L16W",
    "LINE_17_DATES_APPEARANCES",
    "LINE_18_FEES_PER_APP",
    "LINE_18A_FEES_APPEARANCES",
    "LINE_19_NUM_CONFERENCES",
    "L19W",
    "LINE_20_DATES_CONFERENCES",
    "LINE_21_FEES_PER_CONF",
    "LINE_21A_FEES_CONFERENCES",
    "LINE_22_MISC_DESC",
    "LINE_23_FEES_MISC",
    "LINE_24_TOTAL_FEES",
    "LINE_24A_TOTAL_FEES_WORDS",
)

#: What each tag fills in, and an example: ``long name (or L16W / L19W) -> (description, example)``.
#: Used only to build the downloadable tag reference (``fees.exports.tag_reference``). A test asserts
#: every tag the map accepts is covered here (by its long name, or by the name itself when it has
#: no long name), so this table cannot drift from the map. The examples are made up.
TAG_DOCS = {
    "LINE_1_DATE": ("Memo date, written d.m.yyyy (no leading zeros)", "2.10.2026"),
    "LINE_2_MEMO_NUMBER": ("Memo number", "14 of 2026-27"),
    "LINE_5_ADDRESSEE_1": ("Addressee, first line", "M/s Example & Co"),
    "LINE_6_ADDRESSEE_2": ("Addressee, second line (blank if not used)", "Mumbai"),
    "LINE_7_MATTER_NAME": (
        "Matter name. Uses the matter's Short Name when one is set, otherwise the full name",
        "Sample v. Union",
    ),
    "LINE_8_COURT_NAME": ("Caption (court and cause title). Line breaks are kept", "In the High Court"),
    "LINE_9_ADD_LEFT": ("Additional Details, left", "Suit No. 1 of 2026"),
    "LINE_10_ADD_RIGHT": ("Additional Details, right", "Commercial Division"),
    "LINE_11_PLAINTIFF": ("Plaintiff or petitioner name", "Example Traders"),
    "LINE_12_PLAINTIFF_TYPE": ("Plaintiff type, for example Plaintiff or Petitioner", "Plaintiff"),
    "LINE_13_DEFENDANT": ("Defendant or respondent name", "Sample Industries"),
    "LINE_14_DEFENDANT_TYPE": ("Defendant type, for example Defendant or Respondent", "Defendant"),
    "LINE_15_CLIENT": ("Brief on Behalf of (as typed on the matter)", "Example Traders"),
    "LINE_15A_CLIENT_NAME": ("Client: the name chosen from the Clients list on the matter (blank when none)", "Example Holdings Ltd"),
    "LINE_16_NUM_APPEARANCES": ("Number of appearances, as a bare number (blank when 0)", "2"),
    "L16W": ("Number plus the right word (blank when 0)", "1 Appearance / 2 Appearances"),
    "LINE_17_DATES_APPEARANCES": ("Dates of the appearances, as typed", "03.04.2026, 17.04.2026"),
    "LINE_18_FEES_PER_APP": ("Fee per appearance", "15,000"),
    "LINE_18A_FEES_APPEARANCES": ("Total fee for appearances (the amount, or the custom amount)", "30,000"),
    "LINE_19_NUM_CONFERENCES": ("Number of conferences, as a bare number (blank when 0)", "1"),
    "L19W": ("Number plus the right word (blank when 0)", "1 Conference / 3 Conferences"),
    "LINE_20_DATES_CONFERENCES": ("Dates of the conferences, as typed", "10.04.2026"),
    "LINE_21_FEES_PER_CONF": ("Fee per conference", "5,000"),
    "LINE_21A_FEES_CONFERENCES": ("Total fee for conferences (the amount, or the custom amount)", "5,000"),
    "LINE_22_MISC_DESC": ("Description of the drafting or miscellaneous item", "Drafting of written statement"),
    "LINE_23_FEES_MISC": ("Fee for the drafting or miscellaneous item", "10,000"),
    "LINE_24_TOTAL_FEES": ("Total fees (the memo amount)", "45,000"),
    "LINE_24A_TOTAL_FEES_WORDS": ("Total fees in words", "Rupees Forty Five Thousand Only"),
    "MEMO_NAME": ("Your name, from Settings (memo text defaults)", "A. Advocate"),
    "MEMO_DESIGNATION": ("Your designation, from Settings", "Advocate"),
    "MEMO_ADDRESS": ("Your address, from Settings. Line breaks are kept", "12 Sample Road"),
    "MEMO_BANK_DETAILS": ("Your bank details, from Settings. Line breaks are kept", "Sample Bank, A/c 0000"),
    "MEMO_PAN": ("Your PAN, from Settings", "ABCDE1234F"),
    "MEMO_SIGNATURE": (
        "Your signature image, from Settings. Printed only when the memo's signature box is ticked; "
        "otherwise this tag prints nothing",
        "(a picture)",
    ),
    "SHOW_APPEARANCES": (
        "Block kept when the appearances line adds to the total, or the number of appearances is 1 or more",
        "{{#IF_APP}} ... {{/IF_APP}}",
    ),
    "SHOW_CONFERENCES": (
        "Block kept when the conferences line adds to the total, or the number of conferences is 1 or more",
        "{{#IF_CONF}} ... {{/IF_CONF}}",
    ),
    "SHOW_MISC": (
        "Block kept when there is a drafting or miscellaneous fee, or a description",
        "{{#IF_MISC}} ... {{/IF_MISC}}",
    ),
    "SHOW_PLAINTIFF": ("Block kept when a plaintiff name has been entered", "{{#IF_PL}} ... {{/IF_PL}}"),
    "SHOW_DEFENDANT": ("Block kept when a defendant name has been entered", "{{#IF_DEF}} ... {{/IF_DEF}}"),
    "SHOW_PLAINTIFF_TYPE": ("Block kept when a plaintiff type has been chosen or typed", "{{#IF_PL_TYPE}} ... {{/IF_PL_TYPE}}"),
    "SHOW_DEFENDANT_TYPE": ("Block kept when a defendant type has been chosen or typed", "{{#IF_DEF_TYPE}} ... {{/IF_DEF_TYPE}}"),
    "SHOW_CLIENT": ("Block kept when Brief on Behalf of has been entered", "{{#IF_CLIENT}} ... {{/IF_CLIENT}}"),
}

_LINE_PREFIX = re.compile(r"^LINE_(\d+[A-Z]?)_")


def line_short_name(long_name):
    """``LINE_16_NUM_APPEARANCES`` to ``L16``; ``None`` when ``long_name`` has no ``LINE_n_`` prefix."""
    match = _LINE_PREFIX.match(long_name)
    return f"L{match.group(1)}" if match else None


def _build_tag_sets():
    text = set()
    for long_name in LINE_TAGS:
        text.add(long_name)
        short = line_short_name(long_name)
        if short:
            text.add(short)
    for long_name, short, _field in MEMO_TAGS:
        text.update((long_name, short))
    text.update(SIGNATURE_TAGS)
    flags = set(FLAG_ALIASES) | set(FLAG_ALIASES.values())
    return frozenset(text), frozenset(flags)


#: Plain ``{{TAG}}`` names the upload validation accepts, and the flag names allowed in ``{{#F}}``/``{{/F}}``.
TEXT_TAGS, FLAG_TAGS = _build_tag_sets()


def is_known_tag(name):
    """Whether ``name`` (a tag with any section prefix, whitespace trimmed) is accepted (design 8.1)."""
    if name in TEXT_TAGS:
        return True
    return name[:1] in ("#", "/") and name[1:].strip() in FLAG_TAGS


def short_tag(name):
    """Port of ``shortTag``: maps one tag (with an optional ``#`` ``/`` ``^`` prefix) to its short name."""
    tag = name.strip()
    prefix = tag[0] if tag[:1] in ("#", "/", "^") else ""
    core = tag[1:].strip() if prefix else tag
    short = line_short_name(core)
    if short:
        return prefix + short
    if core in FLAG_ALIASES:
        return prefix + FLAG_ALIASES[core]
    return tag


def _count_with_noun(count, one, many):
    if count and count > 0:
        return f"{count} {one if count == 1 else many}"
    return ""


def _setting(settings, field):
    if settings is None:
        return ""
    if isinstance(settings, Mapping):
        value = settings.get(field)
    else:
        value = getattr(settings, field, "")
    return value or ""


def _money(value):
    return format_currency(value) if value else ""


def _text(value):
    return "" if value is None else str(value)


def _base_map(memo):
    num_app = memo.get("num_appearances") or 0
    num_conf = memo.get("num_conferences") or 0
    # Owner round 2026-12: a line is kept whenever it adds to the total, so the Total always equals the sum of the lines shown (the line's
    # own fee, typed or worked out, is not 0), or when its count (appearances, conferences) or description (drafts / misc) is filled in.
    show_app = num_app > 0 or (memo.get("fees_appearances") or 0) != 0
    show_conf = num_conf > 0 or (memo.get("fees_conferences") or 0) != 0
    show_misc = (memo.get("fees_misc") if memo.get("fees_misc") is not None else memo.get("fees_misc_drafting") or 0) != 0 or bool(
        (memo.get("misc_drafting_description") or "").strip())
    plaintiff = memo.get("plaintiff_name") or ""
    defendant = memo.get("defendant_name") or ""
    client = memo.get("client_position") or ""
    total = memo.get("total_fees") or 0
    return {
        "LINE_1_DATE": format_date_unpadded(memo["date"]) if memo.get("date") else "",
        "LINE_2_MEMO_NUMBER": _text(memo.get("memo_number")),
        "LINE_5_ADDRESSEE_1": _text(memo.get("addressee_line1")),
        "LINE_6_ADDRESSEE_2": _text(memo.get("addressee_line2")),
        # The Short Name (when set) is what appears in the Word export.
        "LINE_7_MATTER_NAME": _text(memo.get("matter_short_name") or memo.get("matter_name")),
        "LINE_8_COURT_NAME": _text(memo.get("court_name")),
        "LINE_9_ADD_LEFT": _text(memo.get("additional_details_left")),
        "LINE_10_ADD_RIGHT": _text(memo.get("additional_details_right")),
        "LINE_11_PLAINTIFF": _text(plaintiff),
        "LINE_12_PLAINTIFF_TYPE": _text(memo.get("plaintiff_type")),
        "LINE_13_DEFENDANT": _text(defendant),
        "LINE_14_DEFENDANT_TYPE": _text(memo.get("defendant_type")),
        "LINE_15_CLIENT": _text(client),
        "LINE_15A_CLIENT_NAME": _text(memo.get("client_name")),
        "SHOW_APPEARANCES": show_app,
        "SHOW_CONFERENCES": show_conf,
        "SHOW_MISC": show_misc,
        "SHOW_PLAINTIFF": bool(plaintiff.strip()),
        "SHOW_DEFENDANT": bool(defendant.strip()),
        "SHOW_PLAINTIFF_TYPE": bool((memo.get("plaintiff_type") or "").strip()),
        "SHOW_DEFENDANT_TYPE": bool((memo.get("defendant_type") or "").strip()),
        "SHOW_CLIENT": bool(client.strip()),
        "LINE_16_NUM_APPEARANCES": str(num_app) if num_app else "",
        "L16W": _count_with_noun(num_app, "Appearance", "Appearances"),
        "LINE_17_DATES_APPEARANCES": _text(memo.get("dates_of_appearances")),
        "LINE_18_FEES_PER_APP": _money(memo.get("fees_per_appearance")),
        "LINE_18A_FEES_APPEARANCES": _money(memo.get("fees_appearances")),
        "LINE_19_NUM_CONFERENCES": str(num_conf) if num_conf else "",
        "L19W": _count_with_noun(num_conf, "Conference", "Conferences"),
        "LINE_20_DATES_CONFERENCES": _text(memo.get("dates_of_conferences")),
        "LINE_21_FEES_PER_CONF": _money(memo.get("fees_per_conference")),
        "LINE_21A_FEES_CONFERENCES": _money(memo.get("fees_conferences")),
        "LINE_22_MISC_DESC": _text(memo.get("misc_drafting_description")),
        # Line 23 is the raw miscellaneous / drafting fee (B 7.1).
        "LINE_23_FEES_MISC": _money(memo.get("fees_misc_drafting")),
        "LINE_24_TOTAL_FEES": format_currency(total),
        "LINE_24A_TOTAL_FEES_WORDS": fees_in_words(max(total, 0)),
    }


def build_placeholder_map(memo, settings=None):
    """The full ``tag -> value`` map for one memo: strings for text tags, bools for section flags.

    ``memo`` is the ``memos.get_memo`` dict; ``settings`` is the ``FeesSettings`` row or the dict from
    ``settings.get_settings`` (only the five ``memo_default_*`` fields are read).
    """
    base = _base_map(memo)
    for long_name, _short, field in MEMO_TAGS:
        base[long_name] = _text(_setting(settings, field))
    base[SIGNATURE_TAGS[0]] = ""
    out = dict(base)
    for key, value in base.items():
        short = line_short_name(key)
        if short:
            out[short] = value
        elif key in FLAG_ALIASES:
            out[FLAG_ALIASES[key]] = value
    for long_name, short, _field in MEMO_TAGS:
        out[short] = base[long_name]
    out[SIGNATURE_TAGS[1]] = ""
    return out
