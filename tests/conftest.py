"""Fixtures shared by every test file."""

import pytest

from tests.helpers import CountingWriter, FakeReader, guest, make_coach, signed_in


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def writer():
    return CountingWriter()


@pytest.fixture
def client(reader, writer):
    return signed_in(make_coach(writer), reader)


@pytest.fixture
def stranger(reader, writer):
    return guest(make_coach(writer), reader)
