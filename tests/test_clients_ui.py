"""The Clients page: an agency's clients, each with its own browser sessions on their own proxies.

Run:  uv run pytest tests/test_clients_ui.py   (needs `cd web && npm run build` first)
"""
import os

from tests.ux_harness import FakeApi, browser, needs_ui, open_ui, profile, state  # noqa: F401

ACME = dict(id=1, name="Acme", notes="Monthly retainer, B2B SaaS", created=1)
BETA = dict(id=2, name="Beta Co", notes="", created=2)


def agency():
    return state(clients=[ACME, BETA], profiles=[
        profile(1, "acme-1", client_id=1), profile(2, "acme-2", client_id=1, running_here=True),
        profile(3, "beta-1", client_id=2), profile(4, "loose", client_id=None)])


def shot(page, name):
    if (d := os.environ.get("KESTREL_UX_SHOTS")):
        page.screenshot(path=os.path.join(d, f"clients-{name}.png"), full_page=True)


@needs_ui
def test_an_agency_lands_on_its_clients(browser):
    page = open_ui(browser, FakeApi(agency()))
    page.wait_for_selector("main h1:text-is('Clients')")
    cards = page.locator("[data-client]")
    assert cards.evaluate_all("els => els.map(e => e.dataset.client)") == ["Acme", "Beta Co"]
    acme = page.inner_text("[data-client='Acme']")
    assert "2 browsers" in acme and "1 open" in acme and "Monthly retainer" in acme
    assert "1 browser has no client" in page.inner_text("main")
    shot(page, "list")
    assert not page.errors, page.errors


@needs_ui
def test_a_team_without_clients_still_lands_on_accounts(browser):
    page = open_ui(browser, FakeApi(state()))
    page.wait_for_selector("main h1:text-is('Accounts')")
    page.click("nav[aria-label='Pages'] button:has-text('Clients')")
    page.wait_for_selector("text=No clients yet")
    assert not page.errors, page.errors


@needs_ui
def test_new_client(browser):
    api = FakeApi(state(clients=[]))
    page = open_ui(browser, api, hash="clients")
    page.click("main button:has-text('Add your first client')")
    assert page.is_disabled("#c_go")
    page.fill("#c_name", "Acme")
    page.fill("#c_notes", "retainer")
    page.click("#c_go")
    page.wait_for_selector("[role=dialog]", state="detached")
    assert api.called("POST", "/clients") == [{"name": "Acme", "notes": "retainer"}]


@needs_ui
def test_a_client_shows_only_its_sessions(browser):
    page = open_ui(browser, FakeApi(agency()))
    page.click("[data-client='Acme']")
    page.wait_for_selector("main h1:text-is('Acme')")
    rows = page.inner_text("[role=table]")
    assert "acme-1" in rows and "acme-2" in rows and "beta-1" not in rows and "loose" not in rows
    shot(page, "detail")
    page.click("main button:has-text('All clients')")
    page.wait_for_selector("main h1:text-is('Clients')")


@needs_ui
def test_adding_a_clients_session_needs_a_proxy_and_files_it_under_the_client(browser):
    api = FakeApi(agency())
    page = open_ui(browser, api)
    page.click("[data-client='Beta Co']")
    page.click("main button:has-text('Add one browser') >> nth=0")
    page.wait_for_selector("[role=dialog] >> text=Add a browser for Beta Co")
    assert "required" in page.inner_text("[role=dialog]")
    page.fill("#n_name", "beta-2")
    assert page.is_disabled("#n_go"), "no proxy yet"
    page.fill("#px_host", "http://u:p@9.9.9.9:8080")  # a whole proxy URL fills every field
    shot(page, "add-session")
    page.click("#n_go")
    page.wait_for_selector("[role=dialog]", state="detached")
    [body] = api.called("POST", "/profiles")
    assert body["client_id"] == 2 and body["name"] == "beta-2" and body["proxy"] == "http://u:p@9.9.9.9:8080"


@needs_ui
def test_edit_moves_a_session_between_clients(browser):
    api = FakeApi(agency())
    api.routes[r"GET /profiles/\d+/proxy"] = {"proxy": "http://u:p@1.2.3.4:8080", "name": ""}
    page = open_ui(browser, api, hash="accounts")
    page.wait_for_selector("main h1:text-is('Accounts')")
    shown = lambda: page.locator("[data-account]").evaluate_all("els => els.map(e => e.dataset.account).sort()")
    page.select_option("main select[aria-label='Client']", "2")
    page.wait_for_selector("[data-account='acme-1']", state="detached")  # rows animate out
    assert shown() == ["beta-1"]
    page.select_option("main select[aria-label='Client']", "none")
    page.wait_for_selector("[data-account='beta-1']", state="detached")
    assert shown() == ["loose"]
    page.select_option("main select[aria-label='Client']", "all")
    page.wait_for_selector("[data-account='acme-1']")
    page.click("[data-account='acme-1'] button[aria-label='More for acme-1']")  # the row keeps Edit in its More menu
    page.click("[role=menuitem]:has-text('Edit')")
    page.wait_for_selector("#e_client")
    assert page.input_value("#e_client") == "1"
    page.select_option("#e_client", "2")
    page.click("[role=dialog] button:has-text('Save')")
    page.wait_for_selector("[role=dialog]", state="detached")
    assert api.called("PATCH", "/profiles/1") == [{"name": "acme-1", "client_id": 2}]


@needs_ui
def test_a_client_with_sessions_cant_be_deleted_from_the_page(browser):
    page = open_ui(browser, FakeApi(agency()))
    page.click("[data-client='Acme']")
    page.click("main button:has-text('Edit client')")
    page.wait_for_selector("#c_name")
    assert page.input_value("#c_name") == "Acme"
    assert page.is_disabled("[role=dialog] button:has-text('Delete')")


@needs_ui
def test_a_proxy_list_adds_one_session_per_proxy(browser):
    api = FakeApi(agency())
    api.routes[r"POST /clients/1/sessions"] = {"created": 2, "sessions": []}
    page = open_ui(browser, api)
    page.click("[data-client='Acme']")
    page.click("main button:has-text('Add browsers')")
    page.wait_for_selector("[role=dialog] >> text=Add browsers for Acme")
    assert page.input_value("#bulk_name") == "Acme" and page.locator("#bulk_label").count() == 0
    assert page.is_disabled("#bulk_go") and "{n}" not in page.inner_text("[role=dialog]")
    page.fill("#bulk_proxies", "1.2.3.4:8080:u:p\n\n# provider list\n5.6.7.8:8080:u:p\n")
    assert page.inner_text("#bulk_count") == "2 proxies = 2 browsers" and page.inner_text("#bulk_go") == "Add 2 browsers"
    assert "Named Acme 1, Acme 2" in page.inner_text("[role=dialog]")
    shot(page, "bulk")
    page.click("#bulk_go")
    page.wait_for_selector("[role=dialog]", state="detached")
    assert api.called("POST", "/clients/1/sessions") == [{"proxies": "1.2.3.4:8080:u:p\n\n# provider list\n5.6.7.8:8080:u:p\n", "name": "Acme {n}", "proxy_name": ""}]
