import asyncio

import pytest

from frontdesk import store


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "clinic.db")
    store.init_db(path)
    return path


def run(coro):
    """Run one coroutine. No pytest-asyncio dependency for four tests."""
    return asyncio.run(coro)
