"""Shared fixtures: a store in a temporary folder and a service over it."""

import pytest

from boards import legacy
from boards.db import Store
from boards.service import BoardService

from support import FakeGitHub, FakeTitles, VIDEO, canned_project, legacy_package

# The title the page of VIDEO names, which the fake reader answers with.
VIDEO_TITLE = "黄仁勋专访：算力的未来"


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "boards.db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture
def github():
    return FakeGitHub(canned_project())


@pytest.fixture
def titles():
    return FakeTitles({VIDEO: VIDEO_TITLE})


@pytest.fixture
def service(store, github, titles):
    return BoardService(store, client_factory=lambda token: github, title_fetcher=titles)


@pytest.fixture
def filled(tmp_path):
    """A store holding the three local boards as the legacy import leaves them."""
    store = Store(tmp_path / "filled.db")
    legacy.import_package(store, legacy_package(), {"articles_root": str(tmp_path / "articles"), "study_root": str(tmp_path / "study")})
    try:
        yield store
    finally:
        store.close()


@pytest.fixture
def local(filled, github, titles):
    """A service over the filled store whose GitHub client and title reader are the fake ones."""
    return BoardService(filled, client_factory=lambda token: github, title_fetcher=titles)


@pytest.fixture
def synced(local, github):
    """A service whose task mirror holds the canned Project."""
    local.save_token("ghp_test")
    local.sync_tasks()
    github.writes.clear()
    return local
