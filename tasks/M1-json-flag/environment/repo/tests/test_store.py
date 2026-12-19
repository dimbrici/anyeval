from inventory.store import Store


def test_sorted_and_filtered(db):
    s = Store(db)
    assert [i.sku for i in s.all()] == ["A100", "B200", "C300"]
    assert [i.sku for i in s.all("heavy")] == ["A100"]
