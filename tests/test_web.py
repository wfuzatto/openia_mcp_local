from fastapi.testclient import TestClient

from bridge.api import create_app
from bridge.store import Queue

TOKEN = "a" * 40


def test_local_web_flow(tmp_path):
    queue = Queue(tmp_path / "web.sqlite3")
    app = create_app(queue, TOKEN, {"testclient"})
    with TestClient(app, base_url="http://localhost") as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
        assert client.get("/ui/assets/app.js").status_code == 200
        assert client.get("/ui/assets/unknown").status_code == 404
        session = client.get("/ui/session").json()
        assert TOKEN not in str(session)
        assert client.post("/ui/jobs", json={"message": "Olá"}).status_code == 403
        headers = {"X-CSRF-Token": session["csrf"], "Idempotency-Key": "web-1"}
        assert (
            client.post(
                "/ui/jobs",
                headers={**headers, "Origin": "http://evil.example"},
                json={"message": "Olá"},
            ).status_code
            == 403
        )
        res = client.post("/ui/jobs", headers=headers, json={"message": "Olá"})
        assert res.status_code == 202
        uid = res.json()["id"]
        assert client.get("/ui/history").status_code == 403
        assert client.get("/ui/history", headers=headers).json()["jobs"][0]["id"] == uid
        assert (
            client.post(
                "/ui/jobs", headers=headers, json={"message": "Olá"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/ui/jobs", headers=headers, json={"message": "Outro"}
            ).status_code
            == 409
        )
        assert client.get("/ui/jobs/" + uid).status_code == 403
        job = queue.claim()
        queue.finish(uid, job["ticket"], result="<script>alert(1)</script>")
        assert (
            client.get("/ui/jobs/" + uid, headers=headers)
            .json()["result"]
            .startswith("<script>")
        )
        assert client.get("/", headers={"Host": "evil.example"}).status_code == 403
        assert (
            client.get("/ui/session", headers={"Host": "evil.example"}).status_code
            == 403
        )
        assert client.get("/health").status_code == 401


def test_remote_web_denied(tmp_path):
    app = create_app(Queue(tmp_path / "remote.sqlite3"), TOKEN, {"127.0.0.1"})
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/").status_code == 403
