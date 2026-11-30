"""The page in a real browser: what a visitor does, on a phone and a laptop."""

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.helpers import LONG_TEXT

pytestmark = pytest.mark.e2e

PHONE = {"width": 375, "height": 740}


def answer_every_question(page: Page) -> None:
    while True:
        page.locator("label.option").first.click()
        button = page.locator("#next-button")
        last = button.inner_text() == "See my score"
        button.click()
        if last:
            return


def serious_accessibility_problems(page: Page) -> list[str]:
    results = Axe().run(page)
    return [f"{v['id']}: {v['help']}" for v in results.response["violations"] if v["impact"] in ("serious", "critical")]


def test_a_guest_takes_a_sample_quiz_end_to_end(page: Page, site, fake_firebase, problems):
    page.goto(site)
    page.get_by_role("button", name="Google Cloud basics").click()
    expect(page.locator("#count-text")).to_have_text("Question 1 of 5")
    answer_every_question(page)
    expect(page.locator("#score-title")).to_contain_text("out of 5")
    expect(page.locator(".result")).to_have_count(5)
    assert problems == []


def test_the_page_breaks_no_security_policy(page: Page, site, fake_firebase, problems):
    """A CSP violation is reported as a console error, so none means none."""
    page.goto(site)
    page.get_by_role("button", name="Practise for a sample job").click()
    expect(page.locator("#job-box")).to_be_visible()
    assert problems == []


def test_a_signed_in_visitor_makes_a_quiz_from_text(page: Page, site, fake_firebase, writer, problems):
    page.goto(site)
    page.get_by_role("button", name="Sign in with Google").click()
    expect(page.locator("#account-name")).to_have_text("Test Person")
    expect(page.locator("#account")).to_have_text("Signed in as Test Person")
    page.get_by_role("tab", name="Paste text").click()
    page.get_by_label("Your text").fill(LONG_TEXT)
    calls_before = writer.calls
    page.get_by_role("button", name="Make my quiz").click()
    expect(page.locator("#count-text")).to_have_text("Question 1 of 5")
    assert writer.calls == calls_before + 1
    answer_every_question(page)
    expect(page.locator("#score-title")).to_be_visible()
    assert problems == []


def test_a_refusal_is_shown_in_plain_words(page: Page, site, fake_firebase):
    page.goto(site)
    page.get_by_role("button", name="Sign in with Google").click()
    page.get_by_role("tab", name="Paste text").click()
    page.get_by_label("Your text").fill("Too short.")
    page.get_by_role("button", name="Make my quiz").click()
    expect(page.locator("#start-error")).to_contain_text("isn't enough text")


def test_tabs_work_from_the_keyboard(page: Page, site, fake_firebase):
    page.goto(site)
    page.get_by_role("button", name="Sign in with Google").click()
    page.get_by_role("tab", name="Upload a file").focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("tab", name="Paste a link")).to_be_focused()
    expect(page.get_by_label("Link to a public page")).to_be_visible()


@pytest.mark.parametrize("path", ["/", "/privacy.html", "/terms.html", "/engineering.html"])
def test_pages_have_no_serious_accessibility_problems(page: Page, site, fake_firebase, path):
    page.goto(site + path)
    assert serious_accessibility_problems(page) == []


def test_the_results_page_has_no_serious_accessibility_problems(page: Page, site, fake_firebase):
    page.goto(site)
    page.get_by_role("button", name="Google Cloud basics").click()
    answer_every_question(page)
    expect(page.locator("#score-title")).to_be_visible()
    assert serious_accessibility_problems(page) == []


@pytest.mark.parametrize("path", ["/", "/privacy.html", "/engineering.html"])
def test_nothing_scrolls_sideways_on_a_phone(page: Page, site, fake_firebase, path):
    page.set_viewport_size(PHONE)
    page.goto(site + path)
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0


def test_the_footer_shows_the_running_release(page: Page, site, fake_firebase):
    page.goto(site)
    expect(page.locator("#version")).to_contain_text("Release")
