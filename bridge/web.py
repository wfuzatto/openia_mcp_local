"""Interface local. O navegador recebe uma sessão, nunca o token da API."""

import hashlib
import hmac
import secrets
from pathlib import Path
from uuid import UUID

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware

ASSETS = Path(__file__).resolve().parent / "assets"


def install_web(app, queue, token, runner, message_model, conflict, full):
    session_key = hmac.new(
        token.encode(), b"openia-web-session-v1", hashlib.sha256
    ).hexdigest()
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_key,
        same_site="strict",
        session_cookie="openia_session",
        max_age=3600,
    )

    @app.get("/")
    def home(request: Request):
        if not local_host(request):
            return JSONResponse({"detail": "forbidden"}, 403)
        request.session.setdefault("csrf", secrets.token_urlsafe(32))
        return FileResponse(ASSETS / "index.html", media_type="text/html")

    @app.get("/ui/assets/{name}")
    def asset(name: str, request: Request):
        types = {
            "app.js": "text/javascript",
            "history.js": "text/javascript",
            "style.css": "text/css",
        }
        if not local_host(request) or name not in types:
            return JSONResponse({"detail": "not_found"}, 404)
        return FileResponse(ASSETS / name, media_type=types[name])

    @app.get("/ui/session")
    def session(request: Request):
        if not local_host(request) or "csrf" not in request.session:
            return JSONResponse({"detail": "forbidden"}, 403)
        return {
            "csrf": request.session["csrf"],
            "mode": "automatic" if runner else "work",
        }

    @app.post("/ui/jobs")
    def submit(request: Request, body: message_model):
        if not permitted(request):
            return JSONResponse({"detail": "forbidden"}, 403)
        key = request.headers.get("idempotency-key", "")
        import re

        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", key):
            return JSONResponse({"detail": "invalid_key"}, 422)
        try:
            uid, created = queue.submit(key, body.message)
        except conflict:
            return JSONResponse({"detail": "key_reused"}, 409)
        except full:
            return JSONResponse({"detail": "queue_full"}, 429)
        if runner and created:
            runner.wake()
        return JSONResponse({"id": uid, "created": created}, 202 if created else 200)

    @app.get("/ui/jobs/{uid}")
    def fetch(uid: UUID, request: Request):
        if not permitted(request):
            return JSONResponse({"detail": "forbidden"}, 403)
        job = queue.get(str(uid))
        return job or JSONResponse({"detail": "not_found"}, 404)

    @app.get("/ui/history")
    def history(request: Request):
        if not permitted(request):
            return JSONResponse({"detail": "forbidden"}, 403)
        return {"jobs": queue.recent()}


def local_host(request):
    return request.url.hostname in {"localhost", "127.0.0.1"} and (
        request.headers.get("origin") is None
        or request.headers["origin"]
        == f"{request.url.scheme}://{request.headers.get('host')}"
    )


def permitted(request):
    expected = request.session.get("csrf", "")
    actual = request.headers.get("x-csrf-token", "")
    return (
        local_host(request)
        and bool(expected)
        and secrets.compare_digest(expected, actual)
    )
