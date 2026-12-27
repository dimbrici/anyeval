import pytest
from shop import Cart


def test_zero_quantity_raises_mentioning_quantity():
    cart = Cart()
    with pytest.raises(ValueError) as exc:
        cart.add_item("apple", 0.5, 0)
    assert "quantity" in str(exc.value).lower()


def test_negative_quantity_raises_and_cart_unchanged():
    cart = Cart()
    cart.add_item("apple", 0.5, 2)
    with pytest.raises(ValueError, match="quantity"):
        cart.add_item("apple", 0.5, -1)
    assert cart.quantity_of("apple") == 2
    assert cart.total() == pytest.approx(1.0)


def test_rejected_new_sku_is_not_added():
    cart = Cart()
    with pytest.raises(ValueError):
        cart.add_item("pear", 3.0, -4)
    assert cart.quantity_of("pear") == 0
    assert cart.total() == 0


def test_positive_quantities_still_work():
    cart = Cart()
    cart.add_item("cheese", 2.0, 3)
    assert cart.quantity_of("cheese") == 3
    assert cart.total() == pytest.approx(6.0)


def test_default_quantity_is_one_and_accumulates():
    cart = Cart()
    cart.add_item("bread", 1.0)
    cart.add_item("bread", 1.0, 4)
    assert cart.quantity_of("bread") == 5
