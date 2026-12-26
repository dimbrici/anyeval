from contentkit.handles import product_handle


def test_basic():
    assert product_handle("Blue Widget (XL)") == "blue_widget_xl"


def test_empty_fallback():
    assert product_handle("???") == "item"
