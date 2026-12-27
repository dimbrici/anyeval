from .slug import slugify


def product_handle(name: str, max_len: int = 40) -> str:
    """Turn a product name into a lowercase, underscore-separated ASCII handle."""
    return slugify(name, max_len, sep="_", empty="item")
