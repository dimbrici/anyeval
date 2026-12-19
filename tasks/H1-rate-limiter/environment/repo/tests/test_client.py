import pytest

from shipdesk.client import ApiClient
from shipdesk.errors import NotFound


def test_get_and_list(transport):
    c = ApiClient(transport)
    assert c.get_order(1001)["customer"] == "ann"
    assert [o["id"] for o in c.list_orders()] == [1001, 1002]
    assert [o["id"] for o in c.list_orders("open")] == [1001]


def test_missing(transport):
    with pytest.raises(NotFound):
        ApiClient(transport).get_order(5)
