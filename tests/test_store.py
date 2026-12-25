from concurrent.futures import ThreadPoolExecutor

import pytest

from bridge.store import LEASE, RETENTION, Conflict, Queue


def test_concurrency(tmp_path):
    q = Queue(tmp_path / "data.sqlite3")
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: q.submit("same", "x")[0], range(12)))
        assert len(set(ids)) == 1
        results = list(pool.map(lambda _: q.claim(), range(12)))
        assert len([r for r in results if r]) == 1


def test_restart_and_leases(tmp_path):
    now = 10
    path = tmp_path / "data.sqlite3"
    q = Queue(path, lambda: now)
    uid, _ = q.submit("first", "hello")
    j = q.claim()
    now += LEASE
    q = Queue(path, lambda: now)
    j2 = q.claim()
    with pytest.raises(Conflict):
        q.finish(uid, j["ticket"], result="old")
    assert j2["ticket"] != j["ticket"]
    now += LEASE
    assert q.claim()["id"] == uid
    now += LEASE
    assert q.claim() is None
    assert q.get(uid)["error"] == "lease_expired"
    now += RETENTION
    assert q.get(uid) is None


def test_fifo_and_once(tmp_path):
    q = Queue(tmp_path / "data.sqlite3")
    a, _ = q.submit("1", "a")
    b, _ = q.submit("2", "b")
    j = q.claim()
    assert j["id"] == a and q.claim()["id"] == b
    with pytest.raises(Conflict):
        q.finish(a, "errado", result="bad")
    q.finish(a, j["ticket"], result="ok")
    with pytest.raises(Conflict):
        q.finish(a, j["ticket"], result="again")
    assert q.get(a)["result"] == "ok"
