"""Fee Register data model (design section 2, porting brief section 4 and 9).

Every top-level table carries a ``profile`` foreign key (``accounts.Profile``, ``on_delete=CASCADE``)
so a profile is one separate Fee Register. Money is ``DecimalField(max_digits=14, decimal_places=2)``
(R-DATA-2); dates are ``DateField``; booleans are ``BooleanField``. Case-insensitive uniqueness is
enforced by the database with a functional ``UniqueConstraint`` over ``Lower(name)`` (R-DATA-3), which
works on both PostgreSQL and SQLite. The vestigial desktop columns ``matters.is_custom``,
``memos.tds_rate``, ``payments.memo_amount`` and ``payments.memo_id`` are dropped (R-DATA-1).

This module is Phase 1 schema only: there are no services or views here yet, and it does not import
from ``diary`` (R-SC-3).
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


def money(**kwargs):
    """A money column: ``Decimal(14, 2)`` (R-DATA-2)."""
    return models.DecimalField(max_digits=14, decimal_places=2, **kwargs)


def profile_fk():
    """The owning-profile foreign key every top-level table carries."""
    return models.ForeignKey("accounts.Profile", on_delete=models.CASCADE, related_name="+")


# Firm status values (porting brief section 4: stored and set manually, not derived).
FIRM_ACTIVE = "active"
FIRM_ARCHIVED = "archived"
FIRM_STATUS_CHOICES = [(FIRM_ACTIVE, "Active"), (FIRM_ARCHIVED, "Archived")]


#: The first Plaintiff type and Defendant type lists of a profile (owner round 2026-12); the Settings page edits them.
DEFAULT_PLAINTIFF_TYPES = (
    "Applicant", "Applicants", "Claimant", "Claimants", "Petitioner", "Petitioners", "Plaintiff", "Plaintiffs", "Querist", "Querists",
)
DEFAULT_DEFENDANT_TYPES = ("Defendant", "Defendants", "Respondent", "Respondents")


def default_plaintiff_types():
    """A fresh list of the initial Plaintiff types (a callable default, so rows never share one list)."""
    return list(DEFAULT_PLAINTIFF_TYPES)


def default_defendant_types():
    """A fresh list of the initial Defendant types."""
    return list(DEFAULT_DEFENDANT_TYPES)


#: The initial Mode of payment choices (owner round 2026-11); the drop-down also offers Custom, as the party types do.
DEFAULT_PAYMENT_MODES = ("RTGS", "NEFT", "Cheque", "UPI")


def default_payment_modes():
    """A fresh list of the initial Mode of payment choices."""
    return list(DEFAULT_PAYMENT_MODES)


#: Settings > Email: how the Email buttons on a memo work, who they offer, and the starting text.
EMAIL_METHOD_DRAFT, EMAIL_METHOD_DRAFT_PDF = "draft", "draft_pdf"
EMAIL_RECIPIENTS_BOTH, EMAIL_RECIPIENTS_CONTACT = "both", "contact"
DEFAULT_EMAIL_SUBJECT = "Memo {memo_number}: {matter}"
DEFAULT_EMAIL_BODY = "Dear {nickname},\n\nPlease find the memo for {matter} attached.\n\nRegards"


class FeesSettings(models.Model):
    """One row per profile: all porting-brief section 9 keys plus the new web switches.

    The Electron-only keys (zoom, auto-backup, directories) are dropped. ``data_version`` is bumped in
    the same transaction as every write that affects stored totals or statistics (R-DATA-6); it is used
    to tell a cached statistics result from a stale one.
    """

    profile = models.OneToOneField(
        "accounts.Profile", on_delete=models.CASCADE, related_name="fees_settings"
    )
    # New-memo prefills (used only when the matter has no previous memo).
    default_fees_per_appearance = money(default=0)
    default_fees_per_conference = money(default=0)
    default_fees_misc_drafting = money(default=0)
    default_court_name = models.TextField(blank=True, default="")  # multi-line Caption
    default_tds_rate = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    overdue_days = models.PositiveIntegerField(default=0)
    initial_financial_year = models.CharField(max_length=7, default="2026-27")
    memos_start_year = models.CharField(max_length=7, default="2026-27")
    feebook_start_year = models.CharField(max_length=7, default="2026-27")
    money_unit = models.CharField(max_length=10, default="full")
    money_suffix_thousands = models.CharField(max_length=12, default="k")
    money_suffix_lac = models.CharField(max_length=12, default="lac")
    money_suffix_crore = models.CharField(max_length=12, default="cr")
    hide_payment_when_paid = models.BooleanField(default=False)
    default_lines_enabled = models.BooleanField(default=True)   # kept only for the desktop backup file; no screen shows it
    default_payment_amount = models.CharField(max_length=10, default="zero")
    show_status_dots = models.BooleanField(default=True)
    dashboard_kpis = models.CharField(max_length=500, blank=True, default="")
    # Round 2: new memos start with the signature ticked; the Firms and matters lists open on "all" or "active".
    memo_signature_default = models.BooleanField(default=False)
    list_default_filter = models.CharField(max_length=10, default="all")
    # The order of the memos offered on the payment form: "newest" (default) or "oldest" Memo No. first.
    payment_memo_order = models.CharField(max_length=10, default="newest")
    # Working Days (D262): whether today counts as elapsed for a month whose working days are ticked on the calendar.
    working_today_elapsed = models.BooleanField(default=True)
    # What a NEW payment form starts with: this bank account (none when blank, or when the account is removed) and this Mode.
    default_bank_account = models.ForeignKey("BankAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    default_payment_mode = models.CharField(max_length=100, blank=True, default="")
    # One switch for the Statistics page, the Dashboard page and the Dashboard figures. The Opening page and Items per
    # page are personal choices (FeesUserPrefs), not profile settings.
    statistics_enabled = models.BooleanField(default=True)
    # Owner round (2026-11): every sign of the Bank account on payments can be switched off (Feebook filter and
    # column, the payment form, the Feebook export, the Settings list).
    # Switching Bank off hides it only: stored bank accounts and the banks on payments are kept and backed up.
    show_bank = models.BooleanField(default=True)
    # Owner round (2027-01): the Written Off feature can be switched off. Off hides every Write Off button and tick and
    # treats a written-off memo as unpaid; the flag on the memos is kept, so switching back on restores the write-offs.
    written_off_enabled = models.BooleanField(default=True)
    # Owner round (2026-12): Draft memos can be switched off for a profile (Settings > Memos). Off hides the Drafts and Memos tabs on the
    # Memos page and the Save as Draft button, and the Drafts address goes back to Memos. It cannot be switched off while the profile
    # has a draft memo (fees.services.settings.update_settings).
    draft_memos_enabled = models.BooleanField(default=True)
    # Owner round (2026-11): the Name and Short name boxes of the matter form can each be removed (Settings > Memos > Matter form).
    # Hiding only removes the box: stored names and short names are kept. A matter saved with no name is named "Plaintiff v. Defendant".
    hide_matter_name = models.BooleanField(default=False)
    hide_matter_short_name = models.BooleanField(default=False)
    # Owner round (2026-11): the Memos page (and Draft Memos) can open on All Years instead of the current / latest year (Settings > Years and statistics).
    memos_default_all_years = models.BooleanField(default=False)
    # Owner round: the Email Partner / Email Contact buttons on a memo (Settings > Email). ``email_method``: "draft" opens
    # the mail draft only, "draft_pdf" also downloads the memo's PDF to attach. ``email_recipients``: "both" gives a button for the
    # partner and for the contact (whichever has an address), "contact" gives only the contact's when the matter has both.
    # The subject and body may hold the tags {nickname}, {matter} and {memo_number} (fees.services.memo_mail).
    email_method = models.CharField(max_length=10, default=EMAIL_METHOD_DRAFT)
    email_recipients = models.CharField(max_length=10, default=EMAIL_RECIPIENTS_BOTH)
    email_subject = models.CharField(max_length=200, blank=True, default=DEFAULT_EMAIL_SUBJECT)
    email_body = models.TextField(blank=True, default=DEFAULT_EMAIL_BODY)
    # Owner round (2026-12): when off (Settings > Memos), the "Custom" tick and its number box are hidden on the memo
    # form (creating or editing a memo, and numbering a draft). Only the control is removed: existing memos are
    # untouched, and a memo already carrying a custom number keeps it (an update changes the number only when a new
    # one is typed).
    custom_memo_number_enabled = models.BooleanField(default=True)
    # Owner round (2026-12): per-profile rename of the header-bar labels ({"feebook": "Payments", ...}), edited in
    # Settings > Display. Only the name in the header bar changes; the page, its address, exports and the rest of
    # the app keep their own names.
    header_labels = models.JSONField(default=dict, blank=True)
    # New file-name settings (requirements R-FN-1, R-FN-2).
    export_owner_name = models.CharField(max_length=80, default="Ziyad Madon")
    memo_filename_pattern = models.CharField(max_length=200, blank=True, default="")
    # Memo text defaults (R-SET-7): firm-constant values printed on every memo, no per-memo override.
    memo_default_name = models.CharField(max_length=120, blank=True, default="")
    memo_default_designation = models.CharField(max_length=120, blank=True, default="")
    memo_default_address = models.TextField(blank=True, default="")  # multi-line (R-SET-7, recent change)
    memo_default_bank_details = models.TextField(blank=True, default="")  # multi-line
    memo_default_pan = models.CharField(max_length=20, blank=True, default="")
    # The drop-down lists for a memo's and a matter's Plaintiff type and Defendant type (edited in Settings).
    plaintiff_types = models.JSONField(default=default_plaintiff_types, blank=True)
    defendant_types = models.JSONField(default=default_defendant_types, blank=True)
    payment_modes = models.JSONField(default=default_payment_modes, blank=True)   # the Mode drop-down of the payment form
    # Cache stamp (R-DATA-6).
    data_version = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "fees settings"

    def __str__(self):
        return f"settings of profile {self.profile_id}"


class WordTemplate(models.Model):
    """The uploaded ``.docx`` memo template for a profile (design section 2).

    ``data`` is the file as uploaded; ``prepared`` is the same file with split tags merged (filled in at
    upload time, Phase 5); ``tags`` is the list of placeholder names found. Both binary columns are
    heavy, so reads elsewhere use ``.defer("data", "prepared")``.
    """

    profile = models.OneToOneField(
        "accounts.Profile", on_delete=models.CASCADE, related_name="fees_word_template"
    )
    filename = models.CharField(max_length=255, blank=True, default="")
    data = models.BinaryField(null=True, blank=True)
    prepared = models.BinaryField(null=True, blank=True)
    tags = models.JSONField(default=list, blank=True)
    uploaded_at = models.DateTimeField(auto_now=True)
    # Signature image (R-SET-8): stored per profile, embedded at the MEMO_SIGNATURE tag; read with
    # .defer alongside data/prepared.
    signature_data = models.BinaryField(null=True, blank=True)
    signature_filename = models.CharField(max_length=255, blank=True, default="")
    signature_content_type = models.CharField(max_length=100, blank=True, default="")

    def __str__(self):
        return f"template of profile {self.profile_id}"


class BankAccount(models.Model):
    """A bank account a payment may be received into. Name unique per profile, case-insensitive."""

    profile = profile_fk()
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "profile", name="fees_bankaccount_name_unique_per_profile"
            ),
        ]

    def __str__(self):
        return self.name


class Firm(models.Model):
    """A client firm being billed (porting brief section 4). Name unique per profile, case-insensitive."""

    profile = profile_fk()
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=FIRM_STATUS_CHOICES, default=FIRM_ACTIVE)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "profile", name="fees_firm_name_unique_per_profile"
            ),
        ]
        indexes = [
            models.Index(fields=["profile", "status"], name="fees_firm_profile_status_idx"),
        ]

    def __str__(self):
        return self.name


class Group(models.Model):
    """A sub-division of a firm (DB table "partners"; the UI says "Partner", and said "Group" before the 2026-11 owner round).

    Name unique within the firm, case-insensitive. ``profile`` is carried too so scoped queries and the
    profile purge and clear can filter by profile like every other table; the unique rule stays
    ``(firm, Lower(name))`` per design section 2.
    """

    profile = profile_fk()
    firm = models.ForeignKey(Firm, on_delete=models.CASCADE, related_name="groups")
    name = models.CharField(max_length=200)
    # Owner round: who the Email Partner button on a memo writes to (both optional; no address, no button).
    nickname = models.CharField(max_length=60, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "firm", name="fees_group_name_unique_per_firm"
            ),
        ]
        indexes = [
            models.Index(fields=["profile", "firm"], name="fees_group_profile_firm_idx"),
        ]

    def __str__(self):
        return self.name


class Client(models.Model):
    """The client a matter is for (owner round 2026-11): chosen on the matter, optional. Since owner round 2026-12 a client belongs to
    exactly one firm (like a Partner), and its name is unique within the firm, case-insensitive. Not the Brief on Behalf of text (the
    ``client_position`` field) (the party role typed on a matter and its memos). ``profile`` is carried too, like on ``Group``."""

    profile = profile_fk()
    firm = models.ForeignKey(Firm, on_delete=models.CASCADE, related_name="clients")
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("name"), "firm", name="fees_client_name_unique_per_firm"),
        ]
        indexes = [
            models.Index(fields=["profile", "firm"], name="fees_client_profile_firm_idx"),
        ]

    def __str__(self):
        return self.name


class Matter(models.Model):
    """A case or engagement under one firm and one group. Name unique within the firm, case-insensitive.

    Carries the memo-default text fields (snapshotted onto a memo when it is created) plus
    ``addressee_use_firm_name``. Moving a matter to another firm or group cascades to its memos (done in
    the service layer, Phase 2).
    """

    profile = profile_fk()
    firm = models.ForeignKey(Firm, on_delete=models.CASCADE, related_name="matters")
    # Optional (owner round 2026-11): a matter may have no partner.
    group = models.ForeignKey(Group, null=True, blank=True, on_delete=models.SET_NULL, related_name="matters")
    # Optional; deleting a client leaves its matters with no client.
    client = models.ForeignKey(Client, null=True, blank=True, on_delete=models.SET_NULL, related_name="matters")
    name = models.CharField(max_length=150)
    is_archived = models.BooleanField(default=False)
    short_name = models.CharField(max_length=150, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    # Memo defaults (all optional text).
    addressee_line1 = models.CharField(max_length=300, blank=True, default="")
    addressee_line2 = models.CharField(max_length=300, blank=True, default="")
    court_name = models.TextField(blank=True, default="")  # multi-line Caption
    client_position = models.CharField(max_length=300, blank=True, default="")  # the party the work is for, as typed (was "client")
    additional_details_left = models.TextField(blank=True, default="")
    additional_details_right = models.TextField(blank=True, default="")
    plaintiff_name = models.CharField(max_length=300, blank=True, default="")
    plaintiff_type = models.CharField(max_length=100, blank=True, default="")
    defendant_name = models.CharField(max_length=300, blank=True, default="")
    defendant_type = models.CharField(max_length=100, blank=True, default="")
    addressee_use_firm_name = models.BooleanField(default=False)
    # Owner round: the matter's contact person, whom the Email Contact button on a memo writes to (both optional).
    contact_nickname = models.CharField(max_length=60, blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "firm", name="fees_matter_name_unique_per_firm"
            ),
        ]
        indexes = [
            models.Index(fields=["profile", "firm"], name="fees_matter_profile_firm_idx"),
        ]

    def __str__(self):
        return self.name


class Memo(models.Model):
    """A bill under a matter (porting brief section 4).

    Firm and group are denormalised from the matter (R-DATA-5). The stored totals ``total_fees``,
    ``amount_paid`` (gross), ``amount_received`` (net) and ``amount_tds`` are kept in step in the same
    transaction as every write that affects them (R-DATA-4); they are never negative (check
    constraints). ``memo_number`` is null for a draft and unique per profile when not null.
    """

    profile = profile_fk()
    memo_number = models.CharField(max_length=100, null=True, blank=True)
    financial_year = models.CharField(max_length=7)
    seq = models.IntegerField(default=0)
    date = models.DateField(null=True, blank=True)
    matter = models.ForeignKey(Matter, on_delete=models.PROTECT, related_name="memos")
    firm = models.ForeignKey(Firm, on_delete=models.CASCADE, related_name="memos")
    group = models.ForeignKey(Group, null=True, blank=True, on_delete=models.SET_NULL, related_name="memos")  # the matter's, or none
    # Addressee and case snapshot (taken when the memo is created).
    addressee_line1 = models.CharField(max_length=300)
    addressee_line2 = models.CharField(max_length=300, blank=True, default="")
    court_name = models.TextField(blank=True, default="")  # multi-line Caption
    additional_details_left = models.TextField(blank=True, default="")
    additional_details_right = models.TextField(blank=True, default="")
    plaintiff_name = models.CharField(max_length=300, blank=True, default="")
    plaintiff_type = models.CharField(max_length=100, blank=True, default="")
    defendant_name = models.CharField(max_length=300, blank=True, default="")
    defendant_type = models.CharField(max_length=100, blank=True, default="")
    client_position = models.CharField(max_length=300, blank=True, default="")  # the party the work is for, as typed (was "client")
    # Fee lines.
    num_appearances = models.IntegerField(default=0)
    dates_of_appearances = models.TextField(blank=True, default="")
    fees_per_appearance = money(default=0)
    num_conferences = models.IntegerField(default=0)
    dates_of_conferences = models.TextField(blank=True, default="")
    fees_per_conference = money(default=0)
    misc_drafting_description = models.TextField(blank=True, default="")
    fees_misc_drafting = money(default=0)
    num_drafts = models.IntegerField(default=0)
    written_off = models.BooleanField(default=False)
    is_draft = models.BooleanField(default=False)
    # Embed the signature image at the MEMO_SIGNATURE tag (only if the profile has a signature).
    include_signature = models.BooleanField(default=False)
    # Overrides (null means use the computed value; D3: a custom total of 0 is also "no override").
    custom_fees_appearances = money(null=True, blank=True)
    custom_fees_conferences = money(null=True, blank=True)
    custom_fees_misc = money(null=True, blank=True)
    custom_total_fees = money(null=True, blank=True)
    # Stored totals (R-DATA-4).
    total_fees = money(default=0)
    amount_paid = money(default=0)
    amount_received = money(default=0)
    amount_tds = money(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                "profile",
                "memo_number",
                condition=Q(memo_number__isnull=False),
                name="fees_memo_number_unique_per_profile",
            ),
            models.CheckConstraint(
                condition=Q(total_fees__gte=0), name="fees_memo_total_fees_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(amount_paid__gte=0), name="fees_memo_amount_paid_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(amount_received__gte=0), name="fees_memo_amount_received_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(amount_tds__gte=0), name="fees_memo_amount_tds_not_negative"
            ),
        ]
        indexes = [
            models.Index(fields=["profile", "financial_year"], name="fees_memo_profile_fy_idx"),
            models.Index(fields=["profile", "date"], name="fees_memo_profile_date_idx"),
            models.Index(fields=["profile", "matter"], name="fees_memo_profile_matter_idx"),
            models.Index(fields=["profile", "firm"], name="fees_memo_profile_firm_idx"),
            models.Index(
                fields=["profile", "is_draft", "written_off"], name="fees_memo_profile_state_idx"
            ),
            # The Memos list order (drafts last, newest financial year and number first), so the database need not sort every memo.
            models.Index(
                fields=["profile", "is_draft", "-financial_year", "-seq"], name="fees_memo_profile_list_idx"
            ),
        ]

    def __str__(self):
        return self.memo_number or f"draft memo {self.pk}"


class NumberSequence(models.Model):
    """The last used auto-number for a profile and financial year (unique per profile and FY)."""

    profile = profile_fk()
    financial_year = models.CharField(max_length=7)
    last_seq = models.IntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "financial_year"], name="fees_numbersequence_unique_per_profile_fy"
            ),
        ]

    def __str__(self):
        return f"{self.financial_year}: {self.last_seq}"


class Payment(models.Model):
    """Money received (net), plus TDS withheld by the client (porting brief section 4).

    The legacy ``memo_id`` and ``memo_amount`` columns are dropped; what a memo has been paid comes from
    its allocations. ``payment_details`` is an internal note and must never appear in any export.
    """

    profile = profile_fk()
    amount = money()
    tds_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    auto_tds = models.BooleanField(default=True)
    tds_amount = money(default=0)
    date_of_payment = models.DateField()
    payee = models.CharField(max_length=300, blank=True, default="")
    bank_account = models.ForeignKey(
        BankAccount, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments"
    )
    payment_mode = models.CharField(max_length=100, blank=True, default="")
    payment_details = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["profile", "date_of_payment"], name="fees_payment_profile_date_idx"
            ),
        ]

    def __str__(self):
        return f"payment {self.pk} ({self.amount})"


class Allocation(models.Model):
    """The share of one payment applied to one memo (net plus TDS). A payment has 0, 1 or many.

    This table is the source of truth for what a memo has been paid. ``profile`` is copied for scoped
    queries. The memo is ``PROTECT`` so a service deletes allocations explicitly before a memo.
    """

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="allocations")
    memo = models.ForeignKey(Memo, on_delete=models.PROTECT, related_name="allocations")
    profile = profile_fk()
    amount = money(default=0)
    tds_amount = money(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["profile", "memo"], name="fees_alloc_profile_memo_idx"),
        ]

    def __str__(self):
        return f"allocation {self.pk} (payment {self.payment_id} -> memo {self.memo_id})"


class PeriodAdjustment(models.Model):
    """Manual monthly statistics adjustments per FY month (porting brief section 4).

    ``ov_*`` overrides are null to mean "use the computed value". Month is a calendar month 1 to 12.
    """

    profile = profile_fk()
    financial_year = models.CharField(max_length=7)
    month = models.IntegerField()
    working_days = models.IntegerField(default=0)
    extra_appearances = models.IntegerField(default=0)
    extra_conferences = models.IntegerField(default=0)
    extra_drafts = models.IntegerField(default=0)
    # An amount added to Amount Recovered for the month (Edit Statistics, "Add amount recovered"; D258).
    extra_recovered = money(default=Decimal("0"))
    # Working Days (D262): the days of the month ticked on the calendar (day numbers, sorted), or None when the month uses the
    # typed number. When set, ``working_days`` is kept equal to how many are ticked.
    working_dates = models.JSONField(null=True, blank=True)
    ov_appearances = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    ov_conferences = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    ov_drafts = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    ov_billed = money(null=True, blank=True)
    ov_received = money(null=True, blank=True)
    ov_received_plus_tds = money(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "financial_year", "month"],
                name="fees_periodadjustment_unique_per_profile_fy_month",
            ),
            models.CheckConstraint(
                condition=Q(month__gte=1) & Q(month__lte=12),
                name="fees_periodadjustment_month_1_to_12",
            ),
        ]

    def __str__(self):
        return f"{self.financial_year} month {self.month}"


class SavedView(models.Model):
    """A saved statistics pivot view. Name unique per profile, case-insensitive."""

    profile = profile_fk()
    name = models.CharField(max_length=100)
    measure = models.CharField(max_length=50, blank=True, default="")
    row_dim = models.CharField(max_length=50, blank=True, default="")
    col_dim = models.CharField(max_length=50, blank=True, default="")
    firm = models.ForeignKey(
        Firm, null=True, blank=True, on_delete=models.SET_NULL, related_name="saved_views"
    )
    from_fy = models.CharField(max_length=7, blank=True, default="")
    to_fy = models.CharField(max_length=7, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "profile", name="fees_savedview_name_unique_per_profile"
            ),
        ]

    def __str__(self):
        return self.name


class FeesHistory(models.Model):
    """One line per action in a profile, for the History tab (who did what and when).

    Written by the services (``fees.services.history.record``) in the same transaction as the change. It is a
    short log: ``summary`` says what was done. A memo or payment line also carries ``undo_data`` so the History tab
    can undo it (``fees.services.undo``); every other kind of line has none. Rows
    older than ``HISTORY_RETENTION_DAYS`` (30) are removed by the nightly job (D248).
    ``changes`` lists ``[label, old, new]`` for an edit (display strings, or null) and the main values of a deleted
    record; it is empty for an addition and for rows written before the column existed. ``user`` is empty for work
    done outside a request (an import run from the command line) and when the user was deleted.
    """

    profile = profile_fk()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    at = models.DateTimeField(default=timezone.now)
    action = models.CharField(max_length=20)
    object_type = models.CharField(max_length=20)
    object_id = models.BigIntegerField(null=True, blank=True)
    summary = models.CharField(max_length=300, blank=True, default="")
    changes = models.JSONField(default=list, blank=True)
    #: What Undo needs (``fees.services.undo``): the rows as they were before the action and a fingerprint of how
    #: they were just after it. Null for a line that cannot be undone (every kind of record except memos and payments).
    undo_data = models.JSONField(null=True, blank=True)
    #: When the line was undone (null while it can still be). A line is undone at most once.
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-at", "-id"]
        verbose_name_plural = "fees history"
        indexes = [models.Index(fields=["profile", "at"], name="fees_hist_profile_at_idx")]

    def __str__(self):
        return f"{self.action} {self.object_type} {self.object_id}"


class StatsCache(models.Model):
    """A cached statistics or dashboard result (design section 2 and 11). Never included in backups.

    A row is valid while ``data_version`` matches the profile's settings and (if ``valid_on`` is set) it
    is today. Unique per profile, kind and params hash.
    """

    profile = profile_fk()
    kind = models.CharField(max_length=50)
    params_hash = models.CharField(max_length=64)
    valid_on = models.DateField(null=True, blank=True)
    data_version = models.BigIntegerField(default=0)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "kind", "params_hash"],
                name="fees_statscache_unique_per_profile_kind_params",
            ),
        ]

    def __str__(self):
        return f"{self.kind} cache of profile {self.profile_id}"


class FeesUserPrefs(models.Model):
    """Per-user, per-profile UI state (for example resized column widths), one JSON object per key.

    This is interface state, not fee data: it is never part of a backup (like ``StatsCache``), is
    removed by cascade with the profile or the user, and writing it does not touch the cache stamp.
    """

    profile = profile_fk()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    key = models.CharField(max_length=60)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "user", "key"], name="fees_userprefs_unique_per_profile_user_key"
            ),
        ]

    def __str__(self):
        return f"{self.key} prefs of user {self.user_id}"


class PdfConnection(models.Model):
    """The one Microsoft 365 sign-in the memo PDF export uses (docs/FEES_PDF_EXPORT.md). At most one row, ``pk=1``.

    The tokens are encrypted with ``MS_GRAPH_TOKEN_KEY`` (``fees.exports.pdf_graph``). Like ``OfflineLink`` this table is never
    in a backup file: a backup is emailed and kept off-site, and must not carry a key to the owner's OneDrive. A restore leaves
    it as it is.
    """

    account = models.CharField(max_length=200, blank=True, default="")
    refresh_token = models.TextField(blank=True, default="")
    access_token = models.TextField(blank=True, default="")
    access_expires_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    connected_by = models.CharField(max_length=150, blank=True, default="")
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True, default="")
    last_error_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"PDF connection ({self.account or 'not connected'})"
