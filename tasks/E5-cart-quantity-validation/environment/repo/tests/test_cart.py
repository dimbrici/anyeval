from shop import Cart


def test_add_and_total():
    cart = Cart()
    cart.add_item("apple", 0.5, 4)
    assert cart.total() == 2.0


def test_default_quantity_is_one():
    cart = Cart()
    cart.add_item("pear", 1.25)
    assert cart.quantity_of("pear") == 1
