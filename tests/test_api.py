import subprocess
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bridge.api import create_app
from bridge.store import Queue
from bridge.worker import Runner

AUTH = {"Authorization": "Bearer " + "a" * 40, "Idempotency-Key": "erp-001"}
URL = "/v1/jobs"


def client(q, runner=None):
    return TestClient(create_app(q, "a" * 40, {"testclient"}, runner))


@pytest.fixture
def queue(tmp_path):
    return Queue(tmp_path / "test.sqlite3")


def test_access(queue):
    with client(queue) as c:
        assert c.get("/health").status_code == 401
        assert (
            c.get("/health", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        assert (
            c.get(
                "/health", headers={**AUTH, "Origin": "https://example.com"}
            ).status_code
            == 403
        )
    with TestClient(create_app(queue, "a" * 40, {"127.0.0.1"})) as c:
        assert (
            c.get(
                "/health", headers={**AUTH, "X-Forwarded-For": "127.0.0.1"}
            ).status_code
            == 403
        )


@pytest.mark.parametrize(
    "body",
    [
        {"message": "  "},
        {"prompt": "x"},
        {"message": "x", "cmd": "y"},
        {"message": "a" * 12001},
    ],
)
def test_schema(queue, body):
    with client(queue) as c:
        r = c.post(URL, headers=AUTH, json=body)
        assert r.status_code == 422 and r.json() == {"detail": "invalid_request"}


def test_limits(queue):
    with client(queue) as c:
        assert (
            c.post(URL, headers=AUTH, json={"message": "x" * 70000}).status_code == 413
        )
        assert c.post(URL, headers=AUTH, content="x").status_code == 415
        assert (
            c.post(
                URL,
                headers={"Authorization": AUTH["Authorization"]},
                json={"message": "oi"},
            ).status_code
            == 422
        )
        assert c.get(URL + "/" + str(uuid4()), headers=AUTH).status_code == 404


def test_roundtrip(queue):
    with client(queue) as c:

        def post(msg):
            return c.post(URL, headers=AUTH, json={"message": msg})

        res = post("olá")
        assert res.status_code == 202
        path = res.headers["Location"]
        assert c.get(path, headers=AUTH).json()["status"] == "queued"
        repeat = post("olá")
        assert repeat.status_code == 200 and repeat.json()["id"] == res.json()["id"]
        assert post("outra").status_code == 409
        job = queue.claim()
        data = c.get(path, headers=AUTH).json()
        assert data["status"] == "running"
        assert "ticket" not in data and "message" not in data
        queue.finish(job["id"], job["ticket"], result="Ok!")
        assert c.get(path, headers=AUTH).json()["result"] == "Ok!"


@pytest.mark.parametrize("mode", ["done", "timeout", "error"])
def test_immediate(queue, mode):
    seen = []

    def process(msg):
        seen.append(msg)
        if mode == "timeout":
            raise subprocess.TimeoutExpired("codex", 1)
        if mode == "error":
            raise RuntimeError("privado")
        return "concluído"

    with client(queue, Runner(queue, process)) as c:
        for _ in range(2):
            path = c.post(URL, headers=AUTH, json={"message": "ação"}).headers[
                "Location"
            ]
        for _ in range(100):
            r = c.get(path, headers=AUTH).json()
            if r["status"] in {"done", "failed"}:
                break
            time.sleep(0.01)
        assert seen == ["ação"]
        if mode == "done":
            assert r["result"] == "concluído"
        else:
            assert r["error"] == (
                "timeout" if mode == "timeout" else "processing_failed"
            )
            assert "privado" not in str(r)


def test_full(queue, monkeypatch):
    monkeypatch.setattr("bridge.store.CAPACITY", 1)
    queue.submit("a", "x")
    with client(queue) as c:
        assert c.post(URL, headers=AUTH, json={"message": "oi"}).status_code == 429
