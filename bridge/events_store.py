"""Persistência das assinaturas e entregas MCP Events."""

import base64
import hashlib
import json
import secrets
import time
from datetime import datetime, timezone

EVENT = "job.created"
SCHEMA = {
    "name": EVENT,
    "description": "Novo pedido na fila Openia local.",
    "delivery": ["webhook"],
    "inputSchema": {
        "type": "object",
        "properties": {"queue_id": {"type": "string", "enum": ["local"]}},
        "required": ["queue_id"],
        "additionalProperties": False,
    },
    "payloadSchema": {
        "type": "object",
        "properties": {"queue_id": {"type": "string"}, "job_id": {"type": "string"}},
        "required": ["queue_id", "job_id"],
        "additionalProperties": False,
    },
}


def iso(timestamp):
    return (
        datetime.fromtimestamp(timestamp, timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS subscriptions(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, url TEXT NOT NULL,
        secret TEXT NOT NULL, expires REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
        event_id TEXT NOT NULL, sub_id TEXT NOT NULL, job_id TEXT NOT NULL,
        occurred REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        due REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        PRIMARY KEY(event_id,sub_id))""")


def enqueue(db, uid, now):
    event_id = "evt_" + uid
    db.execute(
        """INSERT INTO deliveries(event_id,sub_id,job_id,occurred,due)
        SELECT ?,id,?,?,? FROM subscriptions WHERE expires>?""",
        (event_id, uid, now, now, now),
    )


def identity(owner, url):
    canonical = json.dumps(
        [owner, EVENT, {"queue_id": "local"}, url],
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sub_" + hashlib.sha256(canonical.encode()).hexdigest()


def signing_key(secret):
    if not isinstance(secret, str) or not secret.startswith("whsec_"):
        raise ValueError("invalid_secret")
    key = base64.b64decode(secret[6:], validate=True)
    if not 24 <= len(key) <= 64:
        raise ValueError("invalid_secret")
    return key


def signed(body, event_id, sub_id, secret, now=None):
    import hmac

    timestamp = str(int(time.time() if now is None else now))
    digest = hmac.digest(
        signing_key(secret), f"{event_id}.{timestamp}.".encode() + body, "sha256"
    )
    return {
        "Content-Type": "application/json",
        "webhook-id": event_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
        "X-MCP-Subscription-Id": sub_id,
    }


def event_body(row):
    return json.dumps(
        {
            "eventId": row["event_id"],
            "name": EVENT,
            "timestamp": iso(row["occurred"]),
            "data": {"queue_id": "local", "job_id": row["job_id"]},
            "cursor": None,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()


class Events:
    def __init__(self, queue, transport, clock=time.time, allowed_owner=None):
        self.queue = queue
        self.transport = transport
        self.clock = clock
        self.allowed_owner = allowed_owner

    def subscribe(self, owner, params):
        if self.allowed_owner is not None and owner != self.allowed_owner:
            raise ValueError("forbidden")
        if params.get("name") != EVENT or params.get("arguments") != {
            "queue_id": "local"
        }:
            raise ValueError("invalid_arguments")
        delivery = params.get("delivery", {})
        if not isinstance(delivery, dict) or delivery.get("mode") != "webhook":
            raise ValueError("invalid_delivery")
        url = delivery.get("url")
        secret = delivery.get("secret")
        signing_key(secret)
        self.transport.validate(url)
        sub_id = identity(owner, url)
        ttl = params.get("ttlMs", 3600000)
        # O servidor concede no máximo uma hora, inclusive para ttlMs null.
        if ttl is None:
            ttl = 3600000
        if type(ttl) is not int or ttl <= 0:
            raise ValueError("invalid_ttl")
        expires = self.clock() + min(ttl, 3600000) / 1000
        challenge = secrets.token_urlsafe(32)
        body = json.dumps(
            {"type": "verification", "challenge": challenge}, separators=(",", ":")
        ).encode()
        headers = signed(
            body, "msg_" + secrets.token_hex(16), sub_id, secret, self.clock()
        )
        try:
            status, raw = self.transport.post(url, body, headers)
            echoed = json.loads(raw).get("challenge", "")
            if (
                not 200 <= status < 300
                or not isinstance(echoed, str)
                or not secrets.compare_digest(echoed, challenge)
            ):
                raise ValueError("challenge_failed")
        except (OSError, ValueError, TypeError) as exc:
            raise CallbackError("challenge_failed") from exc
        with self.queue.transaction() as db:
            db.execute(
                """INSERT INTO subscriptions VALUES (?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET secret=excluded.secret,expires=excluded.expires""",
                (sub_id, owner, url, secret, expires),
            )
        return {
            "id": sub_id,
            "refreshBefore": iso(expires),
            "cursor": None,
            "truncated": False,
        }

    def unsubscribe(self, owner, params):
        if params.get("name") != EVENT or params.get("arguments") != {
            "queue_id": "local"
        }:
            raise ValueError("invalid_arguments")
        delivery = params.get("delivery", {})
        if (
            not isinstance(delivery, dict)
            or delivery.get("mode") != "webhook"
            or not isinstance(delivery.get("url"), str)
        ):
            raise ValueError("invalid_delivery")
        sub_id = identity(owner, delivery["url"])
        with self.queue.transaction() as db:
            db.execute(
                "DELETE FROM subscriptions WHERE id=? AND owner=?", (sub_id, owner)
            )
            db.execute("DELETE FROM deliveries WHERE sub_id=?", (sub_id,))
        return {}

    def deliver_one(self):
        # Reserva persistente evita envio concorrente durante a janela de rede.
        now = self.clock()
        with self.queue.transaction() as db:
            if self.allowed_owner is not None:
                db.execute(
                    "DELETE FROM deliveries WHERE sub_id IN (SELECT id FROM subscriptions WHERE owner<>?)",
                    (self.allowed_owner,),
                )
                db.execute(
                    "DELETE FROM subscriptions WHERE owner<>?", (self.allowed_owner,)
                )
            db.execute(
                "DELETE FROM deliveries WHERE occurred<? AND state IN ('sent','failed')",
                (now - 7 * 86400,),
            )
            db.execute(
                """DELETE FROM deliveries WHERE sub_id IN
                (SELECT id FROM subscriptions WHERE expires<=?)""",
                (now,),
            )
            db.execute("DELETE FROM subscriptions WHERE expires<=?", (now,))
            row = db.execute(
                """SELECT d.*,s.url,s.secret FROM deliveries d
                JOIN subscriptions s ON s.id=d.sub_id
                WHERE d.state='pending' AND d.due<=? ORDER BY d.due LIMIT 1""",
                (now,),
            ).fetchone()
            if not row:
                return False
            row = dict(row)
            db.execute(
                """UPDATE deliveries SET due=?,attempts=attempts+1
                WHERE event_id=? AND sub_id=?""",
                (now + 30, row["event_id"], row["sub_id"]),
            )
        try:
            body = event_body(row)
            headers = signed(body, row["event_id"], row["sub_id"], row["secret"], now)
            status, _ = self.transport.post(row["url"], body, headers)
        except (OSError, ValueError):
            status = 503
        attempts = row["attempts"] + 1
        state = (
            "sent"
            if 200 <= status < 300
            else ("failed" if status in (410, 413) or attempts >= 8 else "pending")
        )
        with self.queue.transaction() as db:
            db.execute(
                """UPDATE deliveries SET state=?,due=? WHERE event_id=? AND sub_id=?""",
                (
                    state,
                    self.clock() + min(300, 2**attempts),
                    row["event_id"],
                    row["sub_id"],
                ),
            )
            if status == 410:
                db.execute("DELETE FROM subscriptions WHERE id=?", (row["sub_id"],))
        return True


class CallbackError(Exception):
    pass
