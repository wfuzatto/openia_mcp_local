import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from bridge.events_store import enqueue, initialize

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / ".runtime"
LEASE = 600
RETENTION = 7 * 86400
MAX_ATTEMPTS = 3
CAPACITY = 100


class Conflict(Exception):
    pass


class Full(Exception):
    pass


class Queue:
    def __init__(self, path=DATA / "jobs.sqlite3", clock=time.time):
        self.path = path
        self.clock = clock
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, idem TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
            message TEXT, status TEXT NOT NULL, created INTEGER NOT NULL,
            updated INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            ticket TEXT, expires INTEGER, result TEXT, error TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS queue_order ON jobs(status,created)")
            initialize(db)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def maintain(self, db, now):
        db.execute(
            "DELETE FROM jobs WHERE status IN ('done','failed') AND updated<=?",
            (now - RETENTION,),
        )
        db.execute(
            """UPDATE jobs SET status='failed', error='expired', updated=?,
        message=NULL WHERE status='queued' AND created<=?""",
            (now, now - RETENTION),
        )
        db.execute(
            """UPDATE jobs SET
        status=CASE WHEN attempts>=? THEN 'failed' ELSE 'queued' END,
        error=CASE WHEN attempts>=? THEN 'lease_expired' ELSE NULL END,
        message=CASE WHEN attempts>=? THEN NULL ELSE message END,
        updated=?,ticket=NULL,expires=NULL WHERE status='running' AND expires<=?""",
            (MAX_ATTEMPTS, MAX_ATTEMPTS, MAX_ATTEMPTS, now, now),
        )

    def submit(self, idem, message):
        digest = hashlib.sha256(message.encode()).hexdigest()
        with self.transaction() as db:
            now = int(self.clock())
            self.maintain(db, now)
            old = db.execute(
                "SELECT id,fingerprint FROM jobs WHERE idem=?", (idem,)
            ).fetchone()
            if old:
                if old["fingerprint"] != digest:
                    raise Conflict()
                return old["id"], False
            if (
                db.execute(
                    "SELECT count(*) FROM jobs WHERE status IN ('queued','running')"
                ).fetchone()[0]
                >= CAPACITY
            ):
                raise Full()
            uid = str(uuid4())
            db.execute(
                """INSERT INTO jobs(id,idem,fingerprint,message,status,created,updated)
            VALUES (?,?,?,?,'queued',?,?)""",
                (uid, idem, digest, message, now, now),
            )
            enqueue(db, uid, now)
            return uid, True

    def get(self, uid):
        with self.transaction() as db:
            self.maintain(db, int(self.clock()))
            row = db.execute(
                """SELECT id,status,created,updated,attempts,result,error
            FROM jobs WHERE id=?""",
                (uid,),
            ).fetchone()
            return dict(row) if row else None

    def counts(self):
        with self.transaction() as db:
            self.maintain(db, int(self.clock()))
            return dict(db.execute("SELECT status,count(*) FROM jobs GROUP BY status"))

    def recent(self):
        with self.transaction() as db:
            self.maintain(db, int(self.clock()))
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,status,created FROM jobs ORDER BY created DESC,rowid DESC LIMIT 50"
                )
            ]

    def claim(self, uid=None):
        with self.transaction() as db:
            now = int(self.clock())
            self.maintain(db, now)
            job = db.execute(
                """SELECT id,message FROM jobs WHERE status='queued'
            AND (? IS NULL OR id=?) ORDER BY created,rowid LIMIT 1""",
                (uid, uid),
            ).fetchone()
            if not job:
                return None
            ticket = secrets.token_urlsafe(24)
            db.execute(
                """UPDATE jobs SET status='running',attempts=attempts+1,
            ticket=?,expires=?,updated=? WHERE id=?""",
                (ticket, now + LEASE, now, job["id"]),
            )
            return dict(job, ticket=ticket, expires=now + LEASE)

    def finish(self, uid, ticket, result=None, error=None):
        if (result is None) == (error is None):
            raise ValueError("Informe resultado ou erro.")
        if result is not None and (not result.strip() or len(result) > 32000):
            raise ValueError("Resposta inválida.")
        with self.transaction() as db:
            now = int(self.clock())
            changed = db.execute(
                """UPDATE jobs SET updated=?,status=?,message=NULL,
            ticket=NULL,expires=NULL,result=?,error=?
            WHERE id=? AND status='running' AND ticket=? AND expires>?""",
                (now, "failed" if error else "done", result, error, uid, ticket, now),
            )
            if not changed.rowcount:
                raise Conflict("Reserva inválida ou vencida.")
