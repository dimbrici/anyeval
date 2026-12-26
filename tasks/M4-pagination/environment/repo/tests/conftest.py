import json

import pytest


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "tasks.json"
    recs = [{"id": i, "title": f"task {i}", "status": "done" if i % 2 == 0 else "open"}
            for i in range(1, 8)]
    path.write_text(json.dumps(recs))
    return str(path)
