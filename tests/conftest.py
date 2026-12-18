from pathlib import Path

import pytest

from src import store

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "deals.json"


@pytest.fixture
def conn():
    c = store.connect(":memory:")
    store.seed(c, FIXTURE)
    yield c
    c.close()
