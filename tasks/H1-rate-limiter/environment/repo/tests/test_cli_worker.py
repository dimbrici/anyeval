import io

from shipdesk import cli
from shipdesk.client import ApiClient
from shipdesk.queue import JobQueue
from shipdesk.worker import Worker


def test_cli_fetch(transport):
    out, err = io.StringIO(), io.StringIO()
    rc = cli.main(["fetch", "1001"], client=ApiClient(transport), out=out, err=err)
    assert rc == 0 and '"customer": "ann"' in out.getvalue()


def test_cli_error(transport):
    out, err = io.StringIO(), io.StringIO()
    assert cli.main(["fetch", "9"], client=ApiClient(transport), out=out, err=err) == 1
    assert "not found" in err.getvalue()


def test_worker(transport):
    q = JobQueue([{"kind": "ship", "order_id": 1001}, {"kind": "fetch", "order_id": 77}])
    w = Worker(ApiClient(transport), q)
    assert w.run_until_idle() == 2
    assert w.results[0]["status"] == "shipped" and len(w.failures) == 1
