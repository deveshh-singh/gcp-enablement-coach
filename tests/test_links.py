"""Reading links that only sometimes come back whole."""

import pytest

from app.coach import (
    DailyLimitReached,
)
from app.sources import Unreadable
from tests.helpers import (
    LONG_TEXT,
    USER,
    FakeReader,
    make_coach,
    signed_in,
)


class FlakyReader(FakeReader):
    """Replies in turn, like a page built by scripts."""

    def __init__(self, *replies, found=LONG_TEXT):
        super().__init__()
        self.replies = list(replies)
        self.found = found

    def read_link(self, link):
        self.links.append(link)
        reply = self.replies.pop(0)
        if reply is None:
            raise Unreadable()
        return reply

    def find_link(self, link):
        self.searches.append(link)
        if self.found is None:
            raise Unreadable()
        return self.found


FULL_PAGE = "A full page. " * 60


def test_second_try_can_rescue_a_link():
    reader = FlakyReader(None, FULL_PAGE)
    assert make_coach().read_link(reader, "https://a.example", USER) == FULL_PAGE
    assert reader.searches == []


def test_partial_page_triggers_a_retry():
    reader = FlakyReader("Loading the job...", FULL_PAGE)
    assert make_coach().read_link(reader, "https://a.example", USER) == FULL_PAGE


def test_search_is_the_last_resort():
    reader = FlakyReader(None, None, found=FULL_PAGE)
    assert make_coach().read_link(reader, "https://a.example", USER) == FULL_PAGE
    assert len(reader.searches) == 1


def test_longest_partial_is_kept_when_search_finds_nothing():
    partial = "A partial page. " * 20
    reader = FlakyReader("Short.", partial, found=None)
    assert make_coach().read_link(reader, "https://a.example", USER) == partial


def test_link_that_never_reads_is_unreadable():
    with pytest.raises(Unreadable):
        make_coach().read_link(FlakyReader(None, None, found=None), "https://a.example", USER)


def test_short_page_gets_the_unreadable_message_not_the_short_text_one(writer):
    reader = FlakyReader("Short.", "Short too.", found=None)
    client = signed_in(make_coach(writer), reader)
    response = client.post("/api/quiz/link", json={"link": "example.com"})
    assert response.status_code == 422
    assert "pasting" in response.json()["detail"]
    assert writer.calls == 0


def test_search_is_charged_at_its_higher_cost():
    reader = FlakyReader(None, None, found=FULL_PAGE)
    with pytest.raises(DailyLimitReached):
        make_coach(daily_model_calls=11).read_link(reader, "https://a.example", USER)
    assert reader.searches == []
