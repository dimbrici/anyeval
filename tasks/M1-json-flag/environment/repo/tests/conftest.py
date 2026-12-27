import json

import pytest


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "stock.json"
    path.write_text(json.dumps([
        {"sku": "B200", "name": "Bolt", "qty": 100, "price": 0.25, "tags": ["hw"]},
        {"sku": "A100", "name": "Anvil", "qty": 2, "price": 149.5, "tags": ["hw", "heavy"]},
        {"sku": "C300", "name": "Cable", "qty": 0, "price": 3.0},
    ]))
    return str(path)
