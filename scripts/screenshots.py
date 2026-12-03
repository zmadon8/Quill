"""Photograph the main pages at phone and desktop widths, for the screenshots workflow.

Run by ``.github/workflows/screenshots.yml`` against a throwaway dev server filled by ``make_screenshot_data``::

    python scripts/screenshots.py --base http://127.0.0.1:8000 --ids ids.json --out screenshots

Credentials come from SCREENSHOT_USER and SCREENSHOT_PASSWORD (set by the workflow). Only requests to the local
server are allowed: anything else is blocked and listed at the end, so a page that reaches for the network shows up.
The script prints file names and failures only, never the environment.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

WIDTHS = {"375": {"width": 375, "height": 800}, "1280": {"width": 1280, "height": 900},
          "1600": {"width": 1600, "height": 900}}
#: Pages taken at one width only: the wide Holdings table shows Index XIRR and Alpha without scrolling (a full-page shot cannot show a scrolled table).
ONLY_AT = {"inv-holdings-wide": "1600"}
#: Widths that take only the pages named in ONLY_AT for them.
NARROW_ONLY = {"1600"}


def pages(ids):
    """(file name, path, optional action) for every page. A page whose id is missing is skipped with a note."""
    fee_tabs = ("memos", "payments", "word", "years", "display", "data")
    out = [
        ("home", "/", None),
        ("diary-subjects", "/caselaw/subjects/", None),
        ("diary-reading", "/caselaw/subjects/{subject}/read/", None),
        ("diary-settings", "/caselaw/profile-settings/", None),
        ("fees-dashboard", "/fees/dashboard/", None),
        ("fees-statistics", "/fees/statistics/", None),
        ("fees-memos", "/fees/memos/", None),
        ("fees-new-memo", "/fees/memos/new/", None),
        ("fees-new-memo-doc", "/fees/memos/new/", "doc_layout"),
        ("fees-new-matter-doc", "/fees/matters/new/?firm={firm}", "doc_layout"),
        ("fees-edit-memo-doc", "/fees/memos/{memo}/edit/", "doc_layout"),
        ("fees-new-payment", "/fees/payments/new/", None),
        ("fees-firm", "/fees/firms/{firm}/", None),
        ("fees-settings", "/fees/settings/", None),
        ("fees-history", "/fees/history/", None),
        ("diary-history", "/caselaw/history/", None),
        ("diary-history-mine", "/caselaw/history/?mine=1", None),
    ]
    out += [(f"fees-settings-{t}", f"/fees/settings/?tab={t}", None) for t in fee_tabs]
    out += [
        ("inv-overview", "/investments/dashboard/", None),
        ("inv-holdings", "/investments/holdings/", None),
        ("inv-holdings-wide", "/investments/holdings/", None),
        ("inv-holdings-scrolled", "/investments/holdings/", "scroll_table"),
        ("inv-investment", "/investments/holdings/{investment}/", None),
        ("inv-buy", "/investments/transactions/buy/", "buy_card"),
        ("inv-add-type", "/investments/holdings/add/", None),
        ("inv-add-investment", "/investments/holdings/add/details/?kind=share", None),
        ("inv-add-fund", "/investments/holdings/add/details/?kind=fund", None),
        ("inv-add-foreign", "/investments/holdings/add/details/?kind=foreign", None),
        ("inv-add-alternative", "/investments/holdings/add/details/?kind=alternative", None),
        ("inv-sell", "/investments/transactions/sell/", None),
        ("inv-sell-held", "/investments/transactions/sell/?instrument={investment}", "sell_card"),
        ("inv-sell-lump", "/investments/transactions/sell/?instrument={lump_investment}", "sell_card"),
        ("inv-investment-lump", "/investments/holdings/{lump_investment}/", None),
        ("inv-investment-lump-example", "/investments/holdings/{lump_example}/", None),
        ("inv-investment-lump-example-floored", "/investments/holdings/{lump_example}/", "floor_on"),
        ("inv-holdings-lump", "/investments/holdings/?type=alternative", None),
        ("inv-transactions-lump", "/investments/transactions/?q=Test+lump+sum", None),
        ("inv-investment-manual", "/investments/holdings/{manual_investment}/", None),
        ("inv-reports", "/investments/reports/", None),
        ("inv-alerts", "/investments/alerts/#alert-settings", None),
        ("inv-settings", "/investments/settings/", None),
        ("inv-history", "/investments/history/", None),
        ("settings-my", "/my-settings/", None),
        ("settings-suite", "/settings/", None),
        ("admin-users", "/users/", None),
    ]
    return out


def scroll_table(page):
    """Scroll the Holdings table to its right edge so the Index XIRR and Alpha columns show (the shot is taken at the table's top)."""
    page.evaluate("document.querySelectorAll('.tw').forEach(function (el) { el.scrollLeft = el.scrollWidth; })")


def set_index_floor(page, base, on):
    """Switch Settings > Investments > General > "Stop the Index line at 0" on or off through the page itself, so later shots see the default again."""
    page.goto(f"{base}/investments/settings/")
    page.wait_for_load_state("load")
    box = page.locator("input[name=index_line_floor_zero]")
    box.set_checked(on)
    page.get_by_role("button", name="Save settings").click()
    page.wait_for_load_state("load")


def set_document_layout(page, base, on):
    """Switch Settings > Memos > Document form layout on or off through the page itself, so later shots see the default again."""
    page.goto(f"{base}/fees/settings/?tab=memos")
    page.wait_for_load_state("load")
    page.locator("input[type=checkbox][name=document_form_layout]").set_checked(on)
    page.locator("form[data-section-form]:has(input[name=document_form_layout]) button[type=submit]").first.click()
    page.wait_for_load_state("load")


def buy_card(page):
    """The Buy page as a person leaves it: a second card added and the "More" fold open on the first."""
    add = page.locator("#add-row")
    if add.count() and add.is_visible():
        add.click()
    for fold in page.locator("details.more-fields").all():
        fold.evaluate("el => { el.open = true; }")


def sell_card(page):
    """The Sell page with a broker chosen where the investment is held, so the grouped figure and the Sell all button show."""
    broker = page.locator("select[name=broker]").first
    values = [v for v in broker.locator("option").evaluate_all("els => els.map(e => e.value)") if v]
    for value in values:
        broker.select_option(value)
        try:
            page.wait_for_function("() => { const b = document.querySelector('.avail-units'); return b && /^[1-9]/.test(b.textContent); }", timeout=3000)
            return
        except Exception:
            continue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--ids", default="ids.json")
    parser.add_argument("--out", default="screenshots")
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    ids = json.loads(Path(args.ids).read_text(encoding="utf-8"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    host = urlparse(args.base).netloc
    blocked, failed, taken = [], [], 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for label, size in WIDTHS.items():
            context = browser.new_context(viewport=size)

            def gate(route, request):
                if urlparse(request.url).netloc == host:
                    route.continue_()
                else:
                    blocked.append(request.url.split("?")[0])
                    route.abort()

            context.route("**/*", gate)
            page = context.new_page()
            page.goto(f"{args.base}/login/")
            page.fill("input[name=username]", os.environ["SCREENSHOT_USER"])
            page.fill("input[name=password]", os.environ["SCREENSHOT_PASSWORD"])
            page.locator("form button[type=submit], form input[type=submit]").first.click()
            page.wait_for_load_state("load")
            if "/login/" in page.url:
                print("Login failed", file=sys.stderr)
                return 1
            doc_layout_on = False
            for name, path, action in pages(ids):
                if ONLY_AT.get(name, label) != label or (label in NARROW_ONLY and name not in ONLY_AT):
                    continue
                if name == "inv-holdings-scrolled" and label != "1280":
                    continue
                try:
                    path = path.format(**ids)
                except KeyError as exc:
                    failed.append(f"{name}: no id {exc}")
                    continue
                if "None" in path:
                    failed.append(f"{name}: id missing")
                    continue
                try:
                    if action == "floor_on":
                        set_index_floor(page, args.base, True)
                    if action == "doc_layout" and not doc_layout_on:
                        set_document_layout(page, args.base, True)
                        doc_layout_on = True
                    elif action != "doc_layout" and doc_layout_on:  # the document pages come together; later shots see the default again
                        set_document_layout(page, args.base, False)
                        doc_layout_on = False
                    response = page.goto(args.base + path)
                    page.wait_for_load_state("load")
                    try:  # fetch-driven content (Fees KPIs, Investments overview) fills in after load
                        page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:
                        pass
                    if response is None or response.status >= 400:
                        failed.append(f"{name}: HTTP {response.status if response else 'none'}")
                        continue
                    if action == "buy_card":
                        buy_card(page)
                    elif action == "sell_card":
                        sell_card(page)
                    elif action == "scroll_table":
                        scroll_table(page)
                    # A full-page capture draws a sticky bar where it sticks in the first viewport, not at the end of the page.
                    page.add_style_tag(content=".button-bar,.save-bar{position:static !important}")
                    page.screenshot(path=str(out / f"{name}-{label}.png"), full_page=True)
                    taken += 1
                except Exception as exc:  # one broken page must not stop the others
                    failed.append(f"{name}: {type(exc).__name__}")
                finally:
                    if action == "floor_on":  # whatever happened, later shots must see the default (off)
                        try:
                            set_index_floor(page, args.base, False)
                        except Exception as exc:
                            failed.append(f"{name}: setting not switched back ({type(exc).__name__})")
            if doc_layout_on:
                try:
                    set_document_layout(page, args.base, False)
                except Exception as exc:
                    failed.append(f"document layout not switched back ({type(exc).__name__})")
            context.close()
        browser.close()

    print(f"{taken} screenshots written to {out}")
    for item in sorted(set(blocked)):
        print(f"BLOCKED external request: {item}")
    for item in failed:
        print(f"FAILED {item}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
