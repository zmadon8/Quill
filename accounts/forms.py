from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import loader
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import landing, programs, shortletters, suite
from .netutil import client_ip
from .models import (
    ROLE_CHOICES,
    FailedLogin,
    Profile,
    prune_failed_logins,
)
from .profiles import live_memberships, set_user_profiles

User = get_user_model()

MAX_FAILED_ATTEMPTS = 5  # per username from one IP address
MAX_FAILED_PER_IP = 20  # from one IP address, any username
MAX_USERNAME_LENGTH = 150  # longer strings cannot be real usernames and are not recorded
LOCKOUT_MINUTES = 15
THROTTLE_MESSAGE = "Too many failed attempts. Try again in 15 minutes."


def _client_ip(request):
    if request is None:
        return ""
    return client_ip(request, 64)


class ThrottledAuthenticationForm(AuthenticationForm):
    remember_me = forms.BooleanField(
        required=False,
        label="Remember me",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["remember_me"].help_text = (
            f"Stay signed in on this device for {settings.REMEMBER_ME_DAYS} days. Leave unticked on a shared computer."
        )

    def _is_throttled(self, username_lower, ip):
        """Keyed on username plus IP, so a stranger elsewhere cannot lock the owner out."""
        since = timezone.now() - timedelta(minutes=LOCKOUT_MINUTES)
        recent = FailedLogin.objects.filter(ip=ip, at__gte=since)
        if recent.count() >= MAX_FAILED_PER_IP:
            return True
        return bool(username_lower) and recent.filter(username_lower=username_lower).count() >= MAX_FAILED_ATTEMPTS

    def clean(self):
        username = (self.cleaned_data.get("username") or "").strip().lower()
        ip = _client_ip(self.request)
        if self._is_throttled(username, ip):
            raise ValidationError(THROTTLE_MESSAGE, code="throttled")
        try:
            cleaned = super().clean()
        except ValidationError:
            prune_failed_logins()
            if username and len(username) <= MAX_USERNAME_LENGTH:
                FailedLogin.objects.create(username_lower=username, ip=ip, at=timezone.now())
            raise
        if username:
            # Only this address's failures are cleared: signing in from one place must not reset the count of guesses made from elsewhere.
            FailedLogin.objects.filter(username_lower=username, ip=ip).delete()
        return cleaned


#: Round 18 (D95): each live profile gets one choice on the user form, so a user may have several (each with its role).
PROFILE_ACCESS_CHOICES = [("", "No access")] + ROLE_CHOICES
PROFILE_FIELD_PREFIX = "profile_"


class ProfileAccessMixin:
    """Adds one "No access / Editor / Reader" field per live Case Law Diary profile (named ``profile_<pk>``)."""

    def _add_profile_fields(self, current=None):
        current = current or {}
        self.access_profiles = list(_live_profiles())
        # Other enabled programs (the Fee Register) get their own profile choices after the diary's.
        for key in programs.enabled_program_keys():
            if key != suite.KEY_DIARY:
                self.access_profiles.extend(_live_profiles(key))
        for profile in self.access_profiles:
            self.fields[f"{PROFILE_FIELD_PREFIX}{profile.pk}"] = forms.ChoiceField(
                choices=PROFILE_ACCESS_CHOICES, required=False, label=profile.name,
                initial=current.get(profile.pk, ""),
            )

    def profile_fields(self):
        """The Case Law Diary per-profile fields, for the template (in profile name order)."""
        return [self[f"{PROFILE_FIELD_PREFIX}{p.pk}"] for p in self.access_profiles if p.program == suite.KEY_DIARY]

    def program_profile_groups(self):
        """[(program name, [fields])] for each other program that has live profiles (the Fee Register)."""
        names = suite.get_names()
        groups = []
        for key in programs.enabled_program_keys():
            if key == suite.KEY_DIARY:
                continue
            fields = [self[f"{PROFILE_FIELD_PREFIX}{p.pk}"] for p in self.access_profiles if p.program == key]
            groups.append((names.get(key, key), fields))
        return groups

    def other_fields(self):
        """Every other field, in form order."""
        names = {f"{PROFILE_FIELD_PREFIX}{p.pk}" for p in self.access_profiles}
        return [field for field in self if field.name not in names]

    def chosen_roles(self, program=suite.KEY_DIARY):
        """{profile: role} for every profile of ``program`` given Editor or Reader."""
        roles = {}
        for profile in self.access_profiles:
            if profile.program != program:
                continue
            role = self.cleaned_data.get(f"{PROFILE_FIELD_PREFIX}{profile.pk}") or ""
            if role:
                roles[profile] = role
        return roles

    def save_profile_access(self, user):
        """Store the chosen roles, one program at a time (a user's profiles of one program are replaced together)."""
        for key in programs.enabled_program_keys():
            set_user_profiles(user, self.chosen_roles(key), key)


def _admin_field():
    return forms.BooleanField(
        required=False,
        label="Admin",
        help_text="Admins manage users, profiles, settings and backups. Their role inside each profile is set above.",
    )


def _landing_field(programs=None):
    return forms.ChoiceField(
        choices=landing.program_choices(programs),
        required=False,
        label="Open after login",
    )


def _live_profiles(program=suite.KEY_DIARY):
    """Live profiles of ``program`` in name order (the default program is the diary, as before)."""
    return Profile.objects.filter(program=program, deleted_at__isnull=True).order_by("name")


def _clean_unique_email(form):
    """A blank email is fine; a used one is refused (ignoring case) so that a reset link goes to one person only."""
    email = (form.cleaned_data.get("email") or "").strip()
    if email and User.objects.filter(email__iexact=email).exclude(pk=form.instance.pk).exists():
        raise ValidationError("Another account already uses this email address.")
    return email


class UserCreateForm(ProfileAccessMixin, UserCreationForm):
    is_admin = _admin_field()

    class Meta:
        model = User
        fields = ("username", "email", "can_see_active", "journal_enabled")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].help_text = "Optional. Needed for \u201cForgot my password\u201d and for emailed backups."
        self._add_profile_fields()

    def clean_email(self):
        return _clean_unique_email(self)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_superuser = bool(self.cleaned_data.get("is_admin"))
        if commit:
            with transaction.atomic():
                user.save()
                self.save_profile_access(user)
        return user


def _set_up_colour_theme(form):
    """The colour theme select (My settings, Display; the Admin's user form). Optional in a POST: left out, it keeps its value."""
    field = form.fields.get("colour_theme")
    if field is not None:
        field.required = False
        field.help_text = ("The colour of buttons, the current tab and links on every page, for you only. Status colours (paid, due, "
                           "overdue, overruled) and the Word and Excel exports never change.")


def _clean_colour_theme(form):
    value = form.cleaned_data.get("colour_theme")
    return value or form.instance.colour_theme or User.THEME_OXBLOOD


class UserEditForm(ProfileAccessMixin, forms.ModelForm):
    new_password = forms.CharField(
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        label="New password (leave blank to keep the current one)",
    )

    is_admin = _admin_field()

    class Meta:
        model = User
        fields = ("username", "email", "is_active", "can_see_active", "journal_enabled")

    def clean_email(self):
        return _clean_unique_email(self)

    def __init__(self, *args, editing_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].help_text = "Optional. Needed for \u201cForgot my password\u201d."
        self.editing_user = editing_user
        self.fields["is_admin"].initial = self.instance.is_superuser
        # Stored roles of every program (the diary and the Fee Register), not the Admin-everywhere view.
        self._add_profile_fields(
            {m.profile_id: m.role for m in live_memberships(self.instance, None, raw=True) if not m.admin_access}
        )

    def clean_new_password(self):
        password = self.cleaned_data.get("new_password")
        if password:
            validate_password(password, self.instance)
        return password

    def clean(self):
        cleaned = super().clean()
        if "is_active" not in cleaned:
            return cleaned
        is_active = cleaned["is_active"]
        is_admin = bool(cleaned.get("is_admin"))
        target = self.instance
        if self.editing_user is not None and target.pk == self.editing_user.pk and not is_active:
            raise ValidationError("You cannot disable your own account.")
        was_active_admin = target.is_active and target.is_superuser
        stays_active_admin = is_active and is_admin
        if was_active_admin and not stays_active_admin:
            others = User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk)
            if not others.exists():
                raise ValidationError(
                    "This is the last active Admin. It cannot be disabled or lose the Admin flag."
                )
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_superuser = bool(self.cleaned_data.get("is_admin"))
        if self.cleaned_data.get("new_password"):
            user.set_password(self.cleaned_data["new_password"])
        if commit:
            with transaction.atomic():
                user.save()
                self.save_profile_access(user)
        return user


class MySettingsForm(forms.ModelForm):
    """What a signed-in user may change about themselves: where to land after login."""

    landing_program = forms.ChoiceField(required=False, label="Open after login")

    class Meta:
        model = User
        fields = ("email", "landing_program", "justify_text", "group_digits", "colour_theme", "header_initials", "remove_citation_hyphen",
                  "investments_period", "investments_start_page")
        labels = {"justify_text": "Justify text"}

    def clean_email(self):
        return _clean_unique_email(self)

    def clean_colour_theme(self):
        return _clean_colour_theme(self)

    def clean_header_initials(self):
        value = (self.cleaned_data.get("header_initials") or "").strip().upper()
        if "header_initials" not in self.data:
            return self.instance.header_initials
        return value

    def clean_citation_style(self):
        value = self.cleaned_data.get("citation_style")
        if "citation_style" not in self.data or not value:
            return self.instance.citation_style or "bubbles"
        return value

    def clean_investments_period(self):
        value = self.cleaned_data.get("investments_period")
        if "investments_period" not in self.data or not value:
            return self.instance.investments_period or "all"
        return value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "investments_period" in self.fields:
            self.fields["investments_period"].required = False
            self.fields["investments_period"].label = "Investments period for returns"
            self.fields["investments_period"].help_text = (
                "The period used for Gain, Portfolio XIRR, index XIRR and Alpha on the Investments Home cards, and for Portfolio XIRR "
                "on Home. All: since the first purchase. A period longer than your history uses the whole history."
            )
        if "header_initials" in self.fields:
            self.fields["header_initials"].required = False
            self.fields["header_initials"].label = "Letters in the header badge"
            self.fields["header_initials"].help_text = (
                "Up to 3 letters shown in the round badge at the top right of every page. Blank: the first letters of your first and last name."
            )
        if "citation_style" in self.fields:
            self.fields["citation_style"].required = False
            self.fields["citation_style"].help_text = (
                "Case Law Diary, on screen. Plain: a hyphen after the Item's text, then each citation and its comment as text, numbered "
                "(a), (b) when there are two or more. Bubbles: each citation and its comment in a bubble that runs on from the text and "
                "carries on to the next line with open ends; when an Item has several citations each bubble starts with its (a), (b) tag."
            )
        if "number_citation_lines" in self.fields:
            self.fields["number_citation_lines"].required = False
            self.fields["number_citation_lines"].help_text = (
                "For the bubble style: number the citations (a), (b) when an Item shows them on separate lines. The plain style always numbers them."
            )
        if "citation_full_size" in self.fields:
            self.fields["citation_full_size"].required = False
            self.fields["citation_full_size"].help_text = (
                "Case Law Diary, on screen: show citations and their comments in the same size as the Item's text. Off: a little smaller."
            )
        if "subjects_crumb_opens_page" in self.fields:
            self.fields["subjects_crumb_opens_page"].required = False
            self.fields["subjects_crumb_opens_page"].help_text = (
                "Case Law Diary, on a Subject or Topic page: what clicking Subjects in the path under the header does. Off: it opens a "
                "table of contents of every Subject (in the side panel, or the Contents drawer on a phone). On: it goes to the Subjects page."
            )
        if "remove_citation_hyphen" in self.fields:
            self.fields["remove_citation_hyphen"].required = False
            self.fields["remove_citation_hyphen"].help_text = (
                "Case Law Diary, on screen, the plain style: leaves out the hyphen between an Item's text and its citations. Off: the hyphen is shown."
            )
        if "email" in self.fields:
            self.fields["email"].help_text = "Used only to email you a link if you forget your password."
        if "justify_text" in self.fields:
            self.fields["justify_text"].required = False
            self.fields["justify_text"].help_text = (
                "Lines up the right-hand edge of the text of Items, Sections and Links To on screen. Off: the text is left-aligned. "
                "The Word export is not affected."
            )
        if "feebook_group_payments" in self.fields:
            self.fields["feebook_group_payments"].required = False
            self.fields["feebook_group_payments"].label = "Feebook: memos paid together on one line"
            self.fields["feebook_group_payments"].help_text = ("Fee Register. When one payment settles several memos, the Feebook shows a single line: the first memo "
                                                               "number followed by & Anr. or & Ors., the details they share, and the total paid and TDS. Click it to see each payment.")
        if "statistics_enabled" in self.fields:
            self.fields["statistics_enabled"].required = False
            self.fields["statistics_enabled"].label = "Statistics and Dashboard"
            self.fields["statistics_enabled"].help_text = ("Fee Register. Shows the Statistics and Dashboard pages and their figures to you. Switched off, both leave "
                                                           "your header and Home, and if your opening page was the Dashboard you open on Memos. Other people using the "
                                                           "same profile are not affected.")
        if "pdf_export" in self.fields:
            self.fields["pdf_export"].required = False
            self.fields["pdf_export"].label = "Memo PDF button"
            self.fields["pdf_export"].help_text = ("Fee Register. Shows a PDF button beside Word on each memo, made from the same Word file "
                                                   "through the owner's Microsoft 365. Off: only Word is offered to you.")
        if "word_button_long" in self.fields:
            self.fields["word_button_long"].required = False
            self.fields["word_button_long"].label = "Name the memo's Word button Save & Download"
            self.fields["word_button_long"].help_text = ("Fee Register. On: the Word button on a memo, and the Word button on the memo form, "
                                                         "read Save & Download. Off: they read Word. The download is the same.")
        if "search_as_word" in self.fields:
            self.fields["search_as_word"].required = False
            self.fields["search_as_word"].label = "Search button as a word"
            self.fields["search_as_word"].help_text = "Shows the word Search on a button in the header instead of the magnifier, in every program."
        if "group_digits" in self.fields:
            self.fields["group_digits"].required = False
            self.fields["group_digits"].help_text = (
                "Adds commas to numbers as you type them (12,34,567.50), in every program. Off: numbers stay as typed. "
                "Commas you type are accepted either way."
            )
        _set_up_colour_theme(self)
        if "landing_program" in self.fields:
            self.fields["landing_program"].choices = landing.program_choices(landing.programs_for(self.instance))


class MyAccountForm(MySettingsForm):
    """The Account section of Account and Profile View: the email address and the letters in the header badge."""

    landing_program = None  # only Start Screens has this field

    class Meta(MySettingsForm.Meta):
        fields = ("email", "header_initials")


class MyStartForm(MySettingsForm):
    """Start Screens: the program that opens after sign-in and the page Investments opens on. (The Case Law Diary and Fee Register
    start pages are saved by their own forms, which the same Start Screens page also carries.)"""

    class Meta(MySettingsForm.Meta):
        fields = ("landing_program", "investments_start_page")

    def clean_landing_program(self):
        value = self.cleaned_data.get("landing_program")
        if "landing_program" not in self.data:
            return self.instance.landing_program  # not on the form that was posted: keep it
        return value

    def clean_investments_start_page(self):
        value = self.cleaned_data.get("investments_start_page")
        if "investments_start_page" not in self.data or not value:
            return self.instance.investments_start_page or "dashboard"
        return value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["investments_start_page"].required = False
        self.fields["investments_start_page"].label = "Investments start page"


class MyCitationForm(MySettingsForm):
    """Case Law Diary > Settings > My number formats: leave out the hyphen before the citation (a personal, on-screen choice)."""

    landing_program = None  # only Start Screens has this field

    class Meta(MySettingsForm.Meta):
        fields = ("citation_style", "number_citation_lines", "citation_full_size", "remove_citation_hyphen", "subjects_crumb_opens_page")


class MyInvestmentsForm(MySettingsForm):
    """Investments > Settings > Display: the period behind the returns on the Overview and Home (a personal choice)."""

    landing_program = None  # only Start Screens has this field

    class Meta(MySettingsForm.Meta):
        fields = ("investments_period",)


class MyFeesDisplayForm(MySettingsForm):
    """Fee Register > Settings > Display > Mine: the four Fee Register switches that belong to the user (they used to sit on My Display).
    The page sends ``fees_display_present`` with them; the view binds this form only then, so a save of another section never
    unticks them."""

    landing_program = None  # only Start Screens has this field

    class Meta(MySettingsForm.Meta):
        fields = ("feebook_group_payments", "statistics_enabled", "pdf_export", "word_button_long")


class MyDisplayForm(MySettingsForm):
    """Display: justify text, commas while typing numbers, colour theme and what Home shows."""

    landing_program = None  # only Start Screens has this field

    class Meta(MySettingsForm.Meta):
        fields = ("justify_text", "group_digits", "search_as_word", "short_thousands", "short_lac", "short_crore", "colour_theme")

    # Home card figures: one tick-box group per program (declared in __init__ from home_cards.metric_catalogue), at most 3 each.
    METRIC_FIELDS = (("home_metrics_diary", suite.KEY_DIARY, "Case Law Diary"), ("home_metrics_fees", suite.KEY_FEES, "Fee Register"),
                     ("home_metrics_investments", suite.KEY_INVESTMENTS, "Investments"))

    SHORT_LETTER_FIELDS = (("short_thousands", "Letters for thousands", "k", "1,000 to 99,999"),
                           ("short_lac", "Letters for lacs", "lac", "1,00,000 to 99,99,999"),
                           ("short_crore", "Letters for crores", "cr", "1,00,00,000 and more"))

    def _clean_short(self, name):
        value = (self.cleaned_data.get(name) or "").strip()
        if name not in self.data:
            return getattr(self.instance, name)
        if not shortletters.valid(value):
            raise forms.ValidationError("Use up to %d letters (spaces, a dot or a hyphen are allowed; no digits)." % shortletters.MAX_LENGTH)
        return value

    def clean_short_thousands(self):
        return self._clean_short("short_thousands")

    def clean_short_lac(self):
        return self._clean_short("short_lac")

    def clean_short_crore(self):
        return self._clean_short("short_crore")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from accounts import home_cards

        for name, label, standard, span in self.SHORT_LETTER_FIELDS:
            if name in self.fields:
                self.fields[name].required = False
                self.fields[name].label = label
                self.fields[name].help_text = ("The letters after a shortened figure from %s, in every program (Fee Register, Investments, Home). "
                                               "Blank: %s." % (span, standard))
                self.fields[name].widget.attrs.update({"placeholder": standard, "size": 8})

        for name, program, title in self.METRIC_FIELDS:
            self.fields[name] = forms.MultipleChoiceField(
                required=False, label=f"Home card figures: {title}", choices=home_cards.metric_catalogue(program),
                widget=forms.CheckboxSelectMultiple,
                help_text=f"Up to {home_cards.MAX_METRICS} figures on the {title} card on Home, shown in the order listed. None ticked: the usual three.")
            self.fields[name].initial = home_cards.chosen_metrics(self.instance, program)
        self._add_detail_fields()

    # Home page details: the Dashboard / Overview items shown below the cards, one tick-box group per program, no limit.
    DETAIL_FIELDS = (("home_details_fees", suite.KEY_FEES, "Fee Register", "Dashboard"),
                     ("home_details_investments", suite.KEY_INVESTMENTS, "Investments", "Home"))

    def _add_detail_fields(self):
        from accounts import home_cards

        for name, program, title, source in self.DETAIL_FIELDS:
            self.fields[name] = forms.MultipleChoiceField(
                required=False, label=f"Home page details: {title}", choices=home_cards.details_catalogue(program),
                widget=forms.CheckboxSelectMultiple,
                help_text=f"Items from the {title} {source} to show below the cards on Home. None ticked: nothing extra.")
            self.fields[name].initial = home_cards.chosen_details(self.instance, program)

    def _clean_metrics(self, name):
        from accounts import home_cards

        value = self.cleaned_data.get(name) or []
        if len(value) > home_cards.MAX_METRICS:
            raise forms.ValidationError(f"Choose at most {home_cards.MAX_METRICS} figures.")
        return value

    def clean_home_metrics_diary(self):
        return self._clean_metrics("home_metrics_diary")

    def clean_home_metrics_fees(self):
        return self._clean_metrics("home_metrics_fees")

    def clean_home_metrics_investments(self):
        return self._clean_metrics("home_metrics_investments")

    def save(self, commit=True):
        """Store the ticked figures, in catalogue order. The page sends ``home_metrics_present`` so that unticking everything means
        the defaults; a POST without it and without a group's key leaves that group as it was."""
        from accounts import home_cards

        stored = dict(self.instance.home_metrics) if isinstance(self.instance.home_metrics, dict) else {}
        present = "home_metrics_present" in self.data
        for name, program, _title in self.METRIC_FIELDS:
            if name not in self.data and not present:
                continue
            picked = set(self.cleaned_data.get(name) or [])
            ordered = [k for k, _l in home_cards.metric_catalogue(program) if k in picked]
            if ordered:
                stored[program] = ordered
            else:
                stored.pop(program, None)
        self.instance.home_metrics = stored
        details = dict(self.instance.home_details) if isinstance(self.instance.home_details, dict) else {}
        present = "home_details_present" in self.data
        for name, program, _title, _source in self.DETAIL_FIELDS:
            if name not in self.data and not present:
                continue
            picked = set(self.cleaned_data.get(name) or [])
            ordered = [k for k, _l in home_cards.details_catalogue(program) if k in picked]
            if ordered:
                details[program] = ordered
            else:
                details.pop(program, None)
        self.instance.home_details = details
        return super().save(commit=commit)


class ProfileForm(forms.ModelForm):
    """Create or rename a profile, and set its Home Page Name and Header Name. Names are unique among live profiles of the
    same program, ignoring case.

    A new profile belongs to ``program`` (the diary by default). When the Fee Register is switched on, creating
    one offers a Program select (Case Law Diary or Fee Register); with only the diary the form is as before.
    Editing or restoring keeps the profile's own program.
    """

    field_order = ["program", "name", "display_name", "header_name"]

    def __init__(self, *args, program=suite.KEY_DIARY, **kwargs):
        super().__init__(*args, **kwargs)
        self.program = self.instance.program if self.instance.pk else program
        keys = programs.enabled_program_keys()
        if self.instance.pk or len(keys) < 2:
            del self.fields["program"]
        else:
            names = suite.get_names()
            self.fields["program"].choices = [(k, names.get(k, k)) for k in keys]
            self.fields["program"].initial = program

    # Not required: a post without a Program (the diary-only screen, older clients) creates a Case Law Diary profile.
    program = forms.ChoiceField(label="Program", choices=[], required=False)

    class Meta:
        model = Profile
        fields = ("name", "display_name", "header_name")
        labels = {"display_name": "Home Page Name", "header_name": "Header Name"}
        help_texts = {
            "display_name": "Optional. The name of this profile on the Home page (and in the browser tab). Leave blank to show the program name.",
            "header_name": "Optional. A shorter name for the header of the program's pages; pointing at it shows the Home Page Name. Leave blank to use the Home Page Name (or, if that is blank too, the program name and this profile's name).",
        }

    def clean_display_name(self):
        return " ".join((self.cleaned_data.get("display_name") or "").split())

    def clean_header_name(self):
        return " ".join((self.cleaned_data.get("header_name") or "").split())

    def clean_program(self):
        # A valid choice (enabled programs only), or the diary when none was posted; used by clean_name.
        self.program = self.cleaned_data.get("program") or suite.KEY_DIARY
        return self.program

    def clean_name(self):
        name = " ".join((self.cleaned_data.get("name") or "").split())
        if not name:
            raise ValidationError("Enter a name.")
        clash = Profile.objects.filter(program=self.program, name__iexact=name, deleted_at__isnull=True)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError("A profile with this name already exists.")
        return name

    def save(self, commit=True):
        profile = super().save(commit=False)
        profile.program = self.program
        if commit:
            profile.save()
        return profile


#: The field label and the clash-message label for the Home page and each known program key. New programs
#: fall back to "<display name> name" / "<display name>" if not listed here, so the form keeps working even
#: before a key is given a bespoke label.
SUITE_NAME_LABELS = {
    suite.KEY_HOME: ("Home page name", "Home page"),
    suite.KEY_DIARY: ("Case law diary name", "Case law diary"),
    suite.KEY_JOURNAL: ("Journal name", "Journal"),
}


class SuiteNamesForm(forms.Form):
    """Rename the Home page and each registered program. Names are shared by every user.

    One text field is built per key: the Home page is always shown, and each program registered in
    ``accounts.programs`` gets a field. While a program (such as the Fee Register) is not yet registered
    it has no field here, so the screen stays exactly as before. The field for key ``k`` is named
    ``<k>_name`` (so ``home_name`` and ``diary_name`` keep their names and behaviour).
    """

    site_name = forms.CharField(
        label="Site name", max_length=suite.MAX_NAME_LENGTH, required=False,
        help_text="The name of the whole website: in emails (the sender's name, subjects, password reset) and the "
                  "browser tab of the Home, Admins, Settings and Help pages. Leave blank for the default.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["site_name"].initial = suite.get_site_name()
        self.fields["site_name"].widget.attrs["placeholder"] = suite.default_site_name()
        self.name_keys = self._name_keys()
        names = suite.get_names()
        for key in self.name_keys:
            field_name = self._field_name(key)
            label = SUITE_NAME_LABELS.get(key, (f"{names.get(key, key)} name", None))[0]
            self.fields[field_name] = forms.CharField(
                label=label, max_length=suite.MAX_NAME_LENGTH, initial=names.get(key, ""),
                # Investments (added later) may be left out of a post: its name then stays as it is.
                required=key not in (suite.KEY_INVESTMENTS, suite.KEY_JOURNAL),
            )

    @staticmethod
    def _name_keys():
        """The Home page followed by every registered program key. The Journal is not a profile program, so it is added
        here (while it is switched on) and is saved on its own."""
        keys = [suite.KEY_HOME, *programs.program_keys()]
        if getattr(settings, "JOURNAL_ENABLED", False):
            keys.append(suite.KEY_JOURNAL)
        return keys

    @staticmethod
    def _field_name(key):
        return f"{key}_name"

    def _clash_label(self, key):
        """The human label used in the "same name as" message for ``key``."""
        bespoke = SUITE_NAME_LABELS.get(key)
        if bespoke is not None:
            return bespoke[1]
        return suite.get_names().get(key, key)

    def clean(self):
        cleaned = super().clean()
        seen = {}
        for key in self.name_keys:
            field = self._field_name(key)
            value = cleaned.get(field)
            if not value:
                continue
            folded = " ".join(value.split()).casefold()
            label = self._clash_label(key)
            if folded in seen:
                self.add_error(field, f"{label} cannot have the same name as {seen[folded]}.")
            else:
                seen[folded] = label
        return cleaned

    def save(self):
        if "site_name" in self.data:  # an older form without the box leaves the name as it is
            suite.set_site_name(self.cleaned_data.get("site_name", ""))
        suite.set_names(
            {key: " ".join(self.cleaned_data[self._field_name(key)].split()) for key in self.name_keys
             if key != suite.KEY_JOURNAL}
        )
        journal = self._field_name(suite.KEY_JOURNAL)
        if journal in self.fields and journal in self.data:  # left out of a post: the name stays as it is
            suite.set_names({suite.KEY_JOURNAL: " ".join(self.cleaned_data[journal].split()) or suite.DEFAULT_NAMES[suite.KEY_JOURNAL]})


class UsernamePasswordResetForm(PasswordResetForm):
    """Forgot my password, by USERNAME (round 17, D91): the link goes to the email address on that account.

    Django's form looks people up by email; this one takes a username instead and finds the one active account with it
    (capitals ignored) that has a password and an email address. Nobody else is told whether such an account exists.
    ``cleaned_data["email"]`` carries the username, because Django's ``save`` passes that value to ``get_users``.
    """

    email = None  # not asked for
    username = forms.CharField(label="Username", max_length=150,
                               widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True,
                                                             "autocapitalize": "none", "spellcheck": "false"}))

    def clean(self):
        cleaned = super().clean()
        cleaned["email"] = (cleaned.get("username") or "").strip()
        return cleaned

    def get_users(self, username):
        user = User._default_manager.filter(username__iexact=(username or "").strip(), is_active=True).first()
        if user is not None and user.has_usable_password() and (user.email or "").strip():
            yield user

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email, html_email_template_name=None):
        """Same as Django's, but From (and Reply-To) come from the shared helper, as for the backup emails."""
        from mailer import sender  # lazy: keeps this module's imports light

        # The website's own name (Madon.co.in), not the host name Django would put here.
        context = {**context, "site_name": sender.site_name()}
        subject = "".join(loader.render_to_string(subject_template_name, context).splitlines())
        message = sender.build_message(subject, loader.render_to_string(email_template_name, context), [to_email])
        if html_email_template_name is not None:
            from django.core.mail import EmailMultiAlternatives

            message = EmailMultiAlternatives(subject, message.body, message.from_email, [to_email], reply_to=message.reply_to)
            message.attach_alternative(loader.render_to_string(html_email_template_name, context), "text/html")
        message.send()

