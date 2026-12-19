import pytest

from shipdesk.transport import FakeTransport


@pytest.fixture
def transport():
    return FakeTransport([
        {"id": 1001, "status": "open", "customer": "ann"},
        {"id": 1002, "status": "shipped", "customer": "bob"},
    ])
