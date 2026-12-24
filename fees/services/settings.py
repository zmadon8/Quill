"""Settings and Bank Account services for the Fee Register (R-SET-1, R-SET-2, R-SET-4, R-SET-7).

Ports ``settingsService.ts`` (``getSettings`` / ``updateSettings`` /
``listBankAccounts`` / ``addBankAccount`` / ``updateBankAccount`` /
``deleteBankAccount``) to the Django ORM. Every function takes ``profile``
(``accounts.Profile``) explicitly as its first argument: a profile is one
separate Fee Register, so there is exactly one ``FeesSettings`` row per profile
(a ``OneToOne``), get-or-created on first read so a first ``get_settings``
returns the model defaults (R-SET-1).

Deviations from the original, deliberate and documented:

* The original raised ``AppError('UNKNOWN', message)`` (which maps to a 500) for
  every settings and bank validation failure. The spec (R-SET-1, brief section
  9) says use a validation error (422) with the SAME message. So this module
  raises ``FeesError("INVALID_SETTINGS", message, status=422)`` for settings and
  bank-name validation (``INVALID_*`` already maps to 422 in ``errors.py``; an
  explicit ``status=422`` is passed for clarity). The user-facing messages are
  kept close to the originals.
* Deleting a bank account still referenced by a payment is REFUSED (R-SET-2
  default) with ``FeesError("BANK_IN_USE", message, status=409)`` BEFORE any
  delete, mirroring the firms ``GROUP_IN_USE`` guard, so the caller gets a clean
  409 rather than the ``SET_NULL`` silently blanking payments.
* The Electron-only keys (``zoom_factor``, all ``backup_*`` / ``auto_backup_*``
  / ``last_*``, ``backup_retention``, ``backup_migrated``, ``word_template_path``)
  are DROPPED (brief section 9 "drop"/"replace"): if present in an update input
  they are IGNORED (not stored, no error). The Word template bytes live on
  ``WordTemplate`` (T5.2), so no ``setWordTemplatePath`` equivalent exists here.

Partial update (brief section 9): ``update_settings`` merges only the provided
known keys onto the existing row then saves. A ``None`` passed for a NOT-NULL
field resets it to that field's default; the default is read from the model
field itself (``FeesSettings._meta.get_field(name).get_default()``) so there is
no duplicated default table to drift. Validation runs per key against the merged
candidate values; unknown and Electron-only keys are skipped silently.

The memo-filename pattern (``memo_filename_pattern``) is validated by
``fees.exports.filenames.validate_pattern`` (unknown placeholder, unbalanced brace
or bracket, over 200 characters); the first error message becomes a 422.

R-DATA-6 (``data_version`` bump): ``update_settings`` and every mutating bank
operation run in one ``transaction.atomic()`` and call ``touch(profile)`` EXACTLY
ONCE (reused from ``memos.py``). Reads (``get_settings`` / ``list_bank_accounts``)
never bump it. No module-level mutable state; ``diary`` is never imported.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models.functions import Lower

from config.comma_numbers import plain_number
from fees.errors import FeesError
from fees.exports.filenames import validate_pattern
from fees.models import BankAccount, FeesSettings, Memo, Payment
from fees.services import history, history_changes, memo_mail
from fees.services.memos import touch

__all__ = [
    "MAX_BANK_ACCOUNTS",
    "MAX_BANK_NAME",
    "MAX_DETAILS",
    "MAX_SUFFIX",
    "MAX_PARTY_TYPES",
    "MAX_PARTY_TYPE",
    "HEADER_LABEL_KEYS",
    "MAX_HEADER_LABEL",
    "party_type_lines",
    "party_types",
    "SETTINGS_KEYS",
    "get_settings",
    "update_settings",
    "list_bank_accounts",
    "add_bank_account",
    "update_bank_account",
    "delete_bank_account",
]

#: A profile may have at most this many bank accounts (original ``MAX_BANK_ACCOUNTS``).
MAX_BANK_ACCOUNTS = 50
#: Bank account names are 1 to 200 characters (R-SET-2).
MAX_BANK_NAME = 200
#: The two additional-details fields are at most this many characters (brief 9).
MAX_DETAILS = 500
#: Money suffixes are at most this many characters (R-SET-4, brief 9).
MAX_SUFFIX = 12
#: A generous cap for the multi-line memo text defaults (TextFields are not
#: DB-bounded; the brief does not cap them tightly, so this only rejects absurd
#: input while leaving line breaks intact).
MAX_MEMO_TEXT = 4000

#: Allowed values for the choice-like text settings.
_DEFAULT_TAB_CHOICES = frozenset(
    ("memos", "dashboard", "statistics", "firms", "feebook", "outstanding", "settings")
)
_MONEY_UNIT_CHOICES = frozenset(("full", "truncated"))
_LIST_FILTER_CHOICES = frozenset(("all", "active"))
_PAYMENT_AMOUNT_CHOICES = frozenset(("zero", "full", "netOfTds"))
_PAYMENT_MEMO_ORDER_CHOICES = frozenset(("newest", "oldest"))

#: The most rows a page may hold (0 means everything on one page).
MAX_ITEMS_PER_PAGE = 1000

#: The financial-year format: YYYY-YY (ported from the original regex).
_FY_RE = re.compile(r"^(\d{4})-(\d{2})$")

#: The settings keys this service accepts in an update input (the brief section 9
#: "yes"/"add" keys). Anything not here (Electron-only or unknown) is ignored.
SETTINGS_KEYS = frozenset(
    (
        "default_fees_per_appearance",
        "default_fees_per_conference",
        "default_fees_misc_drafting",
        "default_court_name",
        "default_tds_rate",
        "overdue_days",
        "initial_financial_year",
        "memos_start_year",
        "feebook_start_year",
        "money_unit",
        "money_suffix_thousands",
        "money_suffix_lac",
        "money_suffix_crore",
        "hide_payment_when_paid",
        "default_lines_enabled",
        "default_payment_amount",
        "payment_memo_order",
        "working_today_elapsed",
        "default_bank_account_id",
        "default_payment_mode",
        "show_status_dots",
        "dashboard_kpis",
        "statistics_enabled",
        "show_bank",
        "written_off_enabled",
        "draft_memos_enabled",
        "hide_matter_name",
        "hide_matter_short_name",
        "memos_default_all_years",
        "memo_signature_default",
        "list_default_filter",
        "export_owner_name",
        "memo_filename_pattern",
        "memo_default_name",
        "memo_default_designation",
        "memo_default_address",
        "memo_default_bank_details",
        "memo_default_pan",
        "plaintiff_types",
        "defendant_types",
        "payment_modes",
        "custom_memo_number_enabled",
        "header_labels",
        "email_method",
        "email_recipients",
        "email_subject",
        "email_body",
    )
)

#: The header-bar entries whose name a profile may rename (Settings > Display): the pages of the Fee Register.
HEADER_LABEL_KEYS = ("statistics", "memos", "firms", "feebook", "outstanding", "history")
#: A renamed header label is at most this many characters.
MAX_HEADER_LABEL = 40


#: Limits of the Plaintiff type and Defendant type lists (an entry has to fit the 100-character type column of a memo and a matter).
MAX_PARTY_TYPES = 50
MAX_PARTY_TYPE = 100

#: The settings keys surfaced by ``get_settings`` (SETTINGS_KEYS plus the cache
#: stamp so a caller can read the current ``data_version`` without a second hop).
_READ_KEYS = tuple(sorted(SETTINGS_KEYS)) + ("data_version",)


def party_type_lines(value):
    """The entries of a Plaintiff / Defendant type list typed one per line, trimmed, blank lines dropped.

    A list (or tuple) is taken as it is, each entry trimmed. Used by the Settings form and by the backup restore."""
    items = value.splitlines() if isinstance(value, str) else list(value or ())
    lines = []
    for item in items:
        text = " ".join(str(item).split())
        if text:
            lines.append(text)
    return lines


def _party_types(value, label):
    """The validated list for ``label`` ("Plaintiff types" or "Defendant types"): at most 50 entries of at most 100
    characters, no two the same in any letter case."""
    if not isinstance(value, (str, list, tuple)):
        raise _invalid(f"{label} must be a list")
    entries = party_type_lines(value)
    if len(entries) > MAX_PARTY_TYPES:
        raise _invalid(f"{label} can have at most {MAX_PARTY_TYPES} entries")
    seen = set()
    for entry in entries:
        if len(entry) > MAX_PARTY_TYPE:
            raise _invalid(f"Each of the {label.lower()} must be at most {MAX_PARTY_TYPE} characters")
        if entry.lower() in seen:
            raise _invalid(f"{label} has \"{entry}\" more than once")
        seen.add(entry.lower())
    return entries


def _invalid(message):
    """A 422 settings validation error (replaces the original ``UNKNOWN`` / 500)."""
    return FeesError("INVALID_SETTINGS", message, status=422)


def _field_default(name):
    """The model default for a settings field (used to reset a NOT-NULL field on None)."""
    return FeesSettings._meta.get_field(name).get_default()


def get_settings(profile):
    """Returns the current settings as a dict, get-or-creating the row (R-SET-1).

    A first read creates the row with the model defaults so the returned dict
    carries ``default_tds_rate`` 10, ``money_unit`` "full", ``export_owner_name``
    "Ziyad Madon", the five memo text defaults blank and the two switches True.
    Read-only: it does NOT bump ``data_version``.
    """
    settings, _created = FeesSettings.objects.get_or_create(profile=profile)
    return {key: getattr(settings, key) for key in _READ_KEYS}


def party_types(profile):
    """``{"plaintiff": [...], "defendant": [...]}``: the Plaintiff type and Defendant type drop-down lists of the profile's memo and matter forms."""
    config = get_settings(profile)
    return {"plaintiff": config["plaintiff_types"], "defendant": config["defendant_types"]}


def payment_modes(profile):
    """The Mode of payment drop-down list of the profile's payment form (Settings > Payments; Custom is always offered too)."""
    return get_settings(profile)["payment_modes"]


# ---------------------------------------------------------------------------
# Per-key validation (ported from updateSettings)
# ---------------------------------------------------------------------------

def _is_valid_financial_year(value):
    """Whether ``value`` is a YYYY-YY string with consecutive years (ported check)."""
    match = _FY_RE.match(str(value))
    if not match:
        return False
    start = int(match.group(1))
    end = int(match.group(2))
    return (start + 1) % 100 == end


#: Settings typed in a number box, where commas (1,000) are accepted.
_NUMBER_KEYS = ("default_tds_rate", "overdue_days", "items_per_page", "default_fees_per_appearance", "default_fees_per_conference",
                "default_fees_misc_drafting")


def _as_decimal(value, message):
    """Coerces ``value`` to ``Decimal`` or raises the 422 validation error."""
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise _invalid(message) from exc


def _validate_candidate(key, value):
    """Validates one merged key/value, returning the value to store (R-SET-1/4/7).

    ``value`` is the merged candidate (never ``None`` here: a ``None`` input has
    already been reset to the field default by ``_merge`` before validation).
    Raises ``FeesError("INVALID_SETTINGS", ...)`` (422) on a bad value.
    """
    if key in _NUMBER_KEYS:
        value = plain_number(value)
    if key == "default_tds_rate":
        rate = _as_decimal(value, "TDS rate must be between 0 and 100")
        if rate < 0 or rate > 100:
            raise _invalid("TDS rate must be between 0 and 100")
        return rate
    if key == "overdue_days":
        message = "Overdue days must be a whole number between 0 and 3650"
        try:
            number = float(value)
        except (ValueError, TypeError) as exc:
            raise _invalid(message) from exc
        if number != int(number):
            raise _invalid(message)
        days = int(number)
        if days < 0 or days > 3650:
            raise _invalid(message)
        return days
    if key == "items_per_page":
        message = f"Items per page must be a whole number between 0 and {MAX_ITEMS_PER_PAGE}, or All"
        if str(value).strip().lower() == "all":
            return 0
        try:
            number = float(value)
            whole = number == int(number)
        except (ValueError, TypeError, OverflowError) as exc:
            raise _invalid(message) from exc
        if not whole or number < 0 or number > MAX_ITEMS_PER_PAGE:
            raise _invalid(message)
        return int(number)
    if key == "default_tab":
        if value not in _DEFAULT_TAB_CHOICES:
            raise _invalid("Invalid default page")
        return value
    if key == "initial_financial_year":
        if not _is_valid_financial_year(value):
            raise _invalid('Initial financial year must be in the form "2026-27"')
        return value
    if key in ("memos_start_year", "feebook_start_year"):
        if not _is_valid_financial_year(value):
            raise _invalid('Start year must be in the form "2026-27"')
        return value
    if key == "money_unit":
        if value not in _MONEY_UNIT_CHOICES:
            raise _invalid("Invalid money display mode")
        return value
    if key in ("money_suffix_thousands", "money_suffix_lac", "money_suffix_crore"):
        text = str(value)
        if len(text) > MAX_SUFFIX:
            raise _invalid(f"Money suffix must be at most {MAX_SUFFIX} characters")
        return text
    if key == "default_payment_amount":
        if value not in _PAYMENT_AMOUNT_CHOICES:
            raise _invalid("Invalid default payment amount")
        return value
    if key == "default_bank_account_id":
        if value in ("", None):
            return None
        try:
            return int(str(value).strip())
        except ValueError as exc:
            raise _invalid("Invalid default bank account") from exc
    if key == "default_payment_mode":
        text = " ".join(str(value).split())
        if len(text) > MAX_PARTY_TYPE:
            raise _invalid(f"The default mode must be at most {MAX_PARTY_TYPE} characters")
        return text
    if key == "payment_memo_order":
        if value not in _PAYMENT_MEMO_ORDER_CHOICES:
            raise _invalid("Invalid memo order")
        return value
    if key == "default_court_name":
        text = str(value)
        if len(text) > MAX_MEMO_TEXT:
            raise _invalid(f"Caption must be at most {MAX_MEMO_TEXT} characters")
        return text
    if key in (
        "default_fees_per_appearance",
        "default_fees_per_conference",
        "default_fees_misc_drafting",
    ):
        amount = _as_decimal(value, "Default fees must be a number of 0 or more")
        if amount < 0:
            raise _invalid("Default fees must be a number of 0 or more")
        return amount
    if key in (
        "hide_payment_when_paid",
        "default_lines_enabled",
        "show_status_dots",
        "statistics_enabled",
        "show_bank",
        "written_off_enabled",
        "draft_memos_enabled",
        "hide_matter_name",
        "hide_matter_short_name",
        "memos_default_all_years",
        "memo_signature_default",
        "custom_memo_number_enabled",
        "working_today_elapsed",
    ):
        return bool(value)
    if key == "header_labels":
        return _header_labels(value)
    if key == "email_method":
        if value not in dict(memo_mail.METHODS):
            raise _invalid("Invalid email method")
        return value
    if key == "email_recipients":
        if value not in dict(memo_mail.RECIPIENT_MODES):
            raise _invalid("Invalid choice of who to email")
        return value
    if key == "email_subject":
        text = " ".join(str(value).split())   # a subject is one line
        if len(text) > memo_mail.MAX_SUBJECT:
            raise _invalid(f"The email subject must be at most {memo_mail.MAX_SUBJECT} characters")
        return text
    if key == "email_body":
        text = str(value).replace("\r\n", "\n").strip()
        if len(text) > memo_mail.MAX_BODY:
            raise _invalid(f"The email body must be at most {memo_mail.MAX_BODY} characters (a longer text may be cut off by the mail program)")
        return text
    if key == "list_default_filter":
        if value not in _LIST_FILTER_CHOICES:
            raise _invalid("Invalid default list filter")
        return value
    if key == "dashboard_kpis":
        return str(value)
    if key == "export_owner_name":
        text = str(value)
        if len(text) > 80:
            raise _invalid("Owner name must be at most 80 characters")
        return text
    if key == "memo_filename_pattern":
        text = str(value)
        if len(text) > 200:
            raise _invalid("File-name pattern must be at most 200 characters")
        errors = validate_pattern(text)
        if errors:
            raise _invalid(errors[0])
        return text
        validate_pattern(text)
        return text
    if key in ("memo_default_name", "memo_default_designation"):
        text = str(value)
        if len(text) > 120:
            raise _invalid("This field must be at most 120 characters")
        return text
    if key in ("plaintiff_types", "defendant_types", "payment_modes"):
        return _party_types(value, {"plaintiff_types": "Plaintiff types", "defendant_types": "Defendant types"}.get(key, "Modes of payment"))
    if key == "memo_default_pan":
        text = str(value)
        if len(text) > 20:
            raise _invalid("PAN must be at most 20 characters")
        return text
    if key in ("memo_default_address", "memo_default_bank_details"):
        # Multi-line TextFields (R-SET-7): keep line breaks; only reject absurd length.
        text = str(value)
        if len(text) > MAX_MEMO_TEXT:
            raise _invalid(f"This field must be at most {MAX_MEMO_TEXT} characters")
        return text
    # A known key with no extra rule: store the raw value.
    return value


def _header_labels(value):
    """The validated ``header_labels`` dict: known pages only, each name trimmed, at most 40 characters, blank dropped."""
    if not isinstance(value, dict):
        raise _invalid("Header names must be a list of page names")
    labels = {}
    for key, raw in value.items():
        name = str(raw or "").strip()
        if key not in HEADER_LABEL_KEYS:
            raise _invalid(f'"{key}" is not a page whose header name can be changed')
        if not name:
            continue
        if len(name) > MAX_HEADER_LABEL:
            raise _invalid(f"A header name must be at most {MAX_HEADER_LABEL} characters")
        labels[key] = name
    return labels


def _merge(settings, data):
    """Applies validated known keys from ``data`` onto ``settings`` (partial update).

    Only keys in ``SETTINGS_KEYS`` are considered; Electron-only and unknown keys
    are skipped silently. A ``None`` for a field resets it to the field's model
    default (R-SET-1: a null on a not-null field resets the default) and is NOT
    validated further. Every other provided value is validated and the coerced
    result is stored. Returns the list of changed model field names.
    """
    changed = []
    for key, raw in data.items():
        if key not in SETTINGS_KEYS:
            continue
        if raw is None:
            value = _field_default(key)
        else:
            value = _validate_candidate(key, raw)
        setattr(settings, key, value)
        changed.append(key)
    return changed


#: Settings whose values are personal or banking details: the History says that they changed, not what they are.
_HISTORY_HIDDEN = frozenset({"memo_default_pan", "memo_default_bank_details"})

#: Settings labels in the History where the plain field name reads badly.
_HISTORY_LABELS = {
    "default_tds_rate": "Default TDS rate (%)",
    "memo_default_pan": "PAN",
    "memo_default_bank_details": "Bank details",
    "memo_default_address": "Address",
    "memo_default_name": "Name on memo",
    "memo_default_designation": "Designation on memo",
    "export_owner_name": "Owner name in exports",
    "header_labels": "Header names",
    "default_bank_account_id": "Default bank account",
    "default_payment_mode": "Default mode of payment",
    "working_today_elapsed": "Today counts as elapsed (Working Days)",
    "email_method": "Email button",
    "email_recipients": "Who to email",
    "email_subject": "Email subject",
    "email_body": "Email body",
}


def _history_changes(before, after, keys):
    """``[[label, old, new], ...]`` for the settings ``keys`` whose stored value differs between the two ``{key: raw value}`` dicts.

    A value in ``_HISTORY_HIDDEN`` shows as ``(set)`` or empty; the others as display text, long ones cut.
    """
    out = []
    for key in sorted(keys):
        old, new = before.get(key), after.get(key)
        if key == "default_bank_account_id":   # show the account's name, not its number
            names = dict(BankAccount.objects.filter(pk__in=[v for v in (old, new) if v]).values_list("pk", "name"))
            old, new = names.get(old), names.get(new)
        if key in _HISTORY_HIDDEN:
            if old != new:
                out.append([_HISTORY_LABELS[key], "(set)" if old else None, ("changed" if old else "(set)") if new else None])
            continue
        old_text, new_text = history_changes.format_value(old), history_changes.format_value(new)
        if old_text != new_text:
            out.append([_HISTORY_LABELS.get(key) or history_changes.label_of(key), old_text, new_text])
    return out


def update_settings(profile, data):
    """Partial-updates the settings row and returns the updated settings dict (R-SET-1).

    Merges only the provided known keys onto the existing row (get-or-created),
    validating each per key (a bad value raises ``FeesError("INVALID_SETTINGS",
    message, status=422)``). A ``None`` resets a field to its model default;
    Electron-only and unknown keys are ignored. The whole merge-save-bump runs in
    one ``transaction.atomic()`` and bumps ``data_version`` exactly once.
    """
    with transaction.atomic():
        settings, _created = FeesSettings.objects.get_or_create(profile=profile)
        if "draft_memos_enabled" in data and data["draft_memos_enabled"] is not None and not data["draft_memos_enabled"]:
            drafts = Memo.objects.filter(profile=profile, is_draft=True).count()
            if drafts:
                raise _invalid(
                    f"Draft memos cannot be switched off while this profile has {drafts} draft memo{'s' if drafts != 1 else ''}. "
                    "Finalise or delete them first."
                )
        before = {key: getattr(settings, key) for key in data if key in SETTINGS_KEYS}
        changed = _merge(settings, data)
        if settings.default_bank_account_id is not None and "default_bank_account_id" in changed:
            if not BankAccount.objects.filter(profile=profile, pk=settings.default_bank_account_id).exists():
                raise _invalid("That bank account is not one of yours")
        if settings.default_payment_mode and "default_payment_mode" in changed:
            if settings.default_payment_mode not in (settings.payment_modes or []):
                raise _invalid("The default mode must be one of the Modes of payment")
        if changed:
            settings.save(update_fields=changed + ["updated_at"])
            after = {key: getattr(settings, key) for key in changed}
            history.record(
                profile, "update", "settings", settings.pk,
                "Changed settings: " + ", ".join(name.replace("_", " ") for name in changed),
                changes=_history_changes(before, after, changed),
            )
        touch(profile)
    return get_settings(profile)


def for_user(config, user):
    """``config`` (a settings dict or a ``FeesSettings`` row) with the switches that belong to the person, not the profile.

    Statistics and Dashboard is chosen by each user (Settings > Fee Register > Display), so the profile's own value is ignored. A dict
    comes back as a copy; a row is changed in memory only (never saved). With no signed-in user, or no ``config``, it is
    returned as it is.
    """
    if config is None or user is None or not getattr(user, "is_authenticated", False):
        return config
    on = bool(getattr(user, "statistics_enabled", True))
    if isinstance(config, dict):
        return {**config, "statistics_enabled": on}
    config.statistics_enabled = on
    return config


# ---------------------------------------------------------------------------
# Bank accounts (R-SET-2)
# ---------------------------------------------------------------------------

def _validate_bank_name(raw):
    """Trims ``raw`` and returns it, or raises the 422 validation error (1 to 200)."""
    clean = (raw or "").strip()
    if len(clean) < 1 or len(clean) > MAX_BANK_NAME:
        raise _invalid(
            f"Bank account name must be between 1 and {MAX_BANK_NAME} characters"
        )
    return clean


def list_bank_accounts(profile):
    """Bank accounts for a profile ordered by ``Lower(name)`` (R-SET-2). Read-only.

    Returns a queryset; does NOT bump ``data_version``.
    """
    return BankAccount.objects.filter(profile=profile).order_by(Lower("name"))


def add_bank_account(profile, name):
    """Adds a bank account (R-SET-2) and returns the ``BankAccount``.

    Validates and trims the name (1 to 200 chars), enforces at most
    ``MAX_BANK_ACCOUNTS`` per profile and rejects a case-insensitive duplicate
    within the profile. One transaction; ``data_version`` bumped once.
    """
    clean = _validate_bank_name(name)
    with transaction.atomic():
        if BankAccount.objects.filter(profile=profile).count() >= MAX_BANK_ACCOUNTS:
            raise _invalid(f"At most {MAX_BANK_ACCOUNTS} bank accounts are allowed")
        if BankAccount.objects.filter(profile=profile, name__iexact=clean).exists():
            raise _invalid(f'Bank account "{clean}" already exists')
        account = BankAccount.objects.create(profile=profile, name=clean)
        history.record(profile, "create", "bank", account.pk, f"Added bank account {clean}")
        touch(profile)
    return account


def update_bank_account(profile, account_id, name):
    """Renames a bank account (R-SET-2) and returns the ``BankAccount``.

    ``BANK_ACCOUNT_NOT_FOUND`` if missing or not in this profile;
    ``INVALID_SETTINGS`` (422) on an invalid or case-insensitively colliding name
    within the profile. One transaction; ``data_version`` bumped once.
    """
    clean = _validate_bank_name(name)
    with transaction.atomic():
        account = BankAccount.objects.filter(profile=profile, pk=account_id).first()
        if account is None:
            raise FeesError(
                "BANK_ACCOUNT_NOT_FOUND", f"Bank account {account_id} not found"
            )
        dupe = (
            BankAccount.objects.filter(profile=profile, name__iexact=clean)
            .exclude(pk=account.pk)
            .exists()
        )
        if dupe:
            raise _invalid(f'Bank account "{clean}" already exists')
        old_name = account.name
        account.name = clean
        account.save(update_fields=["name", "updated_at"])
        history.record(profile, "update", "bank", account.pk, f"Renamed bank account {old_name} to {clean}",
                       changes=[["Name", history_changes.format_value(old_name), history_changes.format_value(clean)]])
        touch(profile)
    return account


def delete_bank_account(profile, account_id):
    """Deletes a bank account (R-SET-2); REFUSES when a payment references it.

    ``BANK_ACCOUNT_NOT_FOUND`` if missing or not in this profile. If any
    ``Payment`` still references the account, raises ``FeesError("BANK_IN_USE",
    message, status=409)`` BEFORE any delete (R-SET-2 default is refuse), so the
    caller gets a clean documented error rather than the ``SET_NULL`` silently
    blanking payments. Otherwise deletes the account. One transaction;
    ``data_version`` bumped once. Returns ``None``.
    """
    with transaction.atomic():
        account = BankAccount.objects.filter(profile=profile, pk=account_id).first()
        if account is None:
            raise FeesError(
                "BANK_ACCOUNT_NOT_FOUND", f"Bank account {account_id} not found"
            )
        if Payment.objects.filter(profile=profile, bank_account=account).exists():
            raise FeesError(
                "BANK_IN_USE",
                "This bank account is used by a payment, so it cannot be removed.",
                status=409,
            )
        name = account.name
        account.delete()
        history.record(profile, "delete", "bank", account_id, f"Removed bank account {name}",
                       changes=[["Name", history_changes.format_value(name), None]])
        touch(profile)
    return None
