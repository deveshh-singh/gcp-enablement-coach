"""CORS, the content security policy and the other security headers."""

from html.parser import HTMLParser
from pathlib import Path

import pytest

from app.main import CLOUD_RUN_URL, CONTENT_SECURITY_POLICY, HEALTH_PATH
from tests.helpers import SITE, preflight

STATIC = Path(__file__).parent.parent / "static"
PAGES = ["index.html", "privacy.html", "terms.html", "engineering.html"]


def cloudflare_header(name):
    """Read one header from the rules Cloudflare applies to the static page."""
    for line in (STATIC / "_headers").read_text().splitlines():
        key, _, value = line.strip().partition(": ")
        if key.lower() == name.lower():
            return value
    raise AssertionError(f"{name} is not in static/_headers")


def test_the_public_site_may_call_the_api(client):
    response = preflight(client, SITE)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == SITE


def test_another_site_may_not_call_the_api(client):
    response = preflight(client, "https://example.com")
    assert "access-control-allow-origin" not in response.headers


def test_the_browser_may_read_answers_sent_to_the_public_site(client):
    response = client.get(HEALTH_PATH, headers={"Origin": SITE})
    assert response.headers["access-control-allow-origin"] == SITE


def test_the_page_can_send_its_sign_in_pass_to_the_api(client):
    response = preflight(client, SITE)
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_the_site_page_may_talk_to_the_api():
    assert CLOUD_RUN_URL in cloudflare_header("Content-Security-Policy")
    assert CLOUD_RUN_URL in (STATIC / "config.js").read_text()


def test_both_copies_of_the_policy_agree():
    """Cloudflare's copy only adds the API's address, which the page there calls."""
    cloudflare = cloudflare_header("Content-Security-Policy").replace(f" {CLOUD_RUN_URL}", "")
    assert cloudflare == CONTENT_SECURITY_POLICY


FIREBASE_ADDRESSES = [
    "https://www.gstatic.com",
    "https://apis.google.com",
    "https://identitytoolkit.googleapis.com",
    "https://securetoken.googleapis.com",
    "https://enablement-coach-ds26.firebaseapp.com",
]


@pytest.mark.parametrize("address", FIREBASE_ADDRESSES)
def test_the_policy_allows_firebase(address):
    assert address in CONTENT_SECURITY_POLICY


def test_no_inline_script_or_style_is_allowed():
    assert "unsafe-inline" not in CONTENT_SECURITY_POLICY
    assert "unsafe-eval" not in CONTENT_SECURITY_POLICY


class InlineCode(HTMLParser):
    """Finds what the policy would block: inline scripts, style blocks, style
    attributes and event handler attributes such as onclick. A real HTML parser
    handles case and spacing, which a regular expression would miss."""

    def __init__(self):
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        names = {name for name, _ in attrs}
        if tag == "script" and "src" not in names:
            self.found.append("inline <script>")
        if tag == "style":
            self.found.append("<style> block")
        if "style" in names:
            self.found.append(f"style attribute on <{tag}>")
        self.found += [f"{name} on <{tag}>" for name in names if name.startswith("on")]


def inline_code(html):
    parser = InlineCode()
    parser.feed(html)
    return parser.found


@pytest.mark.parametrize("page", PAGES)
def test_pages_have_no_inline_script_or_style(page):
    """The policy would block these, so they'd break the page if they crept back in."""
    assert inline_code((STATIC / page).read_text()) == []


def test_the_inline_code_check_catches_what_it_should():
    html = '<SCRIPT>x()</SCRIPT><Style>a{}</Style><p STYLE="x" OnClick="y()"></p><script src="/app.js"></script>'
    assert len(inline_code(html)) == 4


def test_every_response_has_the_security_headers(client):
    headers = client.get(HEALTH_PATH).headers
    assert headers["strict-transport-security"].startswith("max-age=31536000")
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in headers["permissions-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


@pytest.mark.parametrize("name", ["Strict-Transport-Security", "X-Frame-Options", "X-Content-Type-Options", "Permissions-Policy"])
def test_cloudflare_sends_the_same_headers(client, name):
    assert cloudflare_header(name) == client.get(HEALTH_PATH).headers[name]
