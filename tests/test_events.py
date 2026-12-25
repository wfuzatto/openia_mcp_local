import base64
import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bridge.dot_app import create_dot_app
from bridge.events_store import CallbackError, Events, signed, signing_key
from bridge.store import Queue
from bridge.webhook import Transport, public_ip

SECRET = "whsec_" + base64.b64encode(b"x" * 32).decode()
URL = "https://receiver.example.com/callback"
PARAMS = {
    "name": "job.created",
    "arguments": {"queue_id": "local"},
    "delivery": {"mode": "webhook", "url": URL, "secret": SECRET},
}


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.status = 200

    def validate(self, url):
        if url != URL:
            raise ValueError("url")

    def post(self, url, body, headers):
        self.validate(url)
        self.calls.append((body, headers))
        data = json.loads(body)
        return self.status, json.dumps({"challenge": data.get("challenge")}).encode()


@pytest.fixture
def setup(tmp_path):
    clock = [1000]
    queue = Queue(tmp_path / "jobs.sqlite3", clock=lambda: clock[0])
    transport = FakeTransport()
    events = Events(queue, transport, clock=lambda: clock[0])
    return queue, transport, events, clock


def test_signed():
    body = b'{"a":1}'
    headers = signed(body, "evt_1", "sub_1", SECRET, 123)
    expected = hmac.digest(b"x" * 32, b"evt_1.123." + body, hashlib.sha256)
    assert headers["webhook-signature"] == "v1," + base64.b64encode(expected).decode()
    with pytest.raises(ValueError):
        signing_key("whsec_YQ==")


def test_subscription_delivery(setup):
    queue, transport, events, clock = setup
    sub = events.subscribe("owner", PARAMS)
    assert json.loads(transport.calls[0][0])["type"] == "verification"
    assert events.subscribe("owner", PARAMS)["id"] == sub["id"]
    uid, _ = queue.submit("a", "hello")
    queue.submit("a", "hello")
    assert events.deliver_one()
    body, headers = transport.calls[-1]
    assert json.loads(body)["data"]["job_id"] == uid
    assert headers["X-MCP-Subscription-Id"] == sub["id"]
    assert not events.deliver_one()
    events.unsubscribe("other", PARAMS)
    queue.submit("b", "other")
    events.unsubscribe("owner", PARAMS)
    assert not events.deliver_one()


def test_retry_expiration(setup):
    queue, transport, events, clock = setup
    events.subscribe("owner", {**PARAMS, "ttlMs": 100000})
    queue.submit("a", "hello")
    transport.status = 503
    assert events.deliver_one()
    first = json.loads(transport.calls[-1][0])["eventId"]
    clock[0] += 3
    transport.status = 200
    assert events.deliver_one()
    assert json.loads(transport.calls[-1][0])["eventId"] == first
    clock[0] += 101
    queue.submit("b", "after expiry")
    assert not events.deliver_one()


def test_challenge_failure(setup):
    _, transport, events, _ = setup
    transport.status = 403
    with pytest.raises(CallbackError):
        events.subscribe("owner", PARAMS)


def test_transport_rejects():
    t = Transport(["receiver.example.com"])
    assert t.validate(URL).hostname == "receiver.example.com"
    for url in [
        "http://receiver.example.com/x",
        "https://127.0.0.1/x",
        "https://receiver.example.com.evil/x",
        "https://user@receiver.example.com/x",
        "https://receiver.example.com:8443/x",
    ]:
        with pytest.raises(ValueError):
            t.validate(url)
    for ip in [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
    ]:
        assert not public_ip(ip)


def test_rpc(setup):
    queue, transport, _, _ = setup

    def auth(token):
        if token != "valid":
            raise ValueError()
        return "owner"

    app = create_dot_app(
        queue,
        transport,
        auth,
        "https://example.com/mcp",
        "https://issuer.example",
        False,
    )
    with TestClient(app) as client:

        def rpc(method, params=None):
            return client.post(
                "/mcp",
                headers={"Authorization": "Bearer valid"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": method,
                    "params": params or {},
                },
            ).json()

        assert client.post("/mcp", json={}).status_code == 401
        assert rpc("initialize")["result"]["capabilities"]["events"] == {}
        assert rpc("events/list")["result"]["events"][0]["name"] == "job.created"
        assert "id" in rpc("events/subscribe", PARAMS)["result"]
        uid, _ = queue.submit(str(uuid4()), "teste")
        job = rpc("tools/call", {"name": "reservar_pedido", "arguments": {"id": uid}})[
            "result"
        ]["structuredContent"]["job"]
        result = rpc(
            "tools/call",
            {
                "name": "concluir_pedido",
                "arguments": {"id": uid, "ticket": job["ticket"], "resposta": "ok"},
            },
        )
        assert result["result"]["structuredContent"]["status"] == "done"
        assert queue.get(uid)["result"] == "ok"
        assert rpc("events/unsubscribe", PARAMS)["result"] == {}
