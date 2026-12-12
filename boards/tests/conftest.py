"""Shared fixtures: a store in a temporary folder and a service over it."""

import pytest

from boards import legacy
from boards.db import Store
from boards.service import BoardService

from support import FakeGitHub, canned_project, legacy_package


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
def service(store, github):
    return BoardService(store, client_factory=lambda token: github)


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
def local(filled, github):
    """A service over the filled store whose GitHub client is the fake one."""
    return BoardService(filled, client_factory=lambda token: github)


@pytest.fixture
def synced(local, github):
    """A service whose task mirror holds the canned Project."""
    local.save_token("ghp_test")
    local.sync_tasks()
    github.writes.clear()
    return local
