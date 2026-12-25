import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from bridge.store import Conflict, Full


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=12000)


def create_app(queue, token, allowed, runner=None):
    if len(token) < 32:
        raise ValueError("Token local curto.")

    @asynccontextmanager
    async def lifecycle(app):
        if runner:
            runner.start()
        try:
            yield
        finally:
            if runner:
                runner.stop()

    app = FastAPI(
        title="Openia Local",
        version="1.0.0",
        lifespan=lifecycle,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if (
            not request.client
            or request.client.host not in allowed
            or "origin" in request.headers
        ):
            return JSONResponse({"detail": "forbidden"}, 403)
        auth = request.headers.get("authorization", "").encode()
        if not secrets.compare_digest(auth, ("Bearer " + token).encode()):
            return JSONResponse(
                {"detail": "unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"}
            )
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or not length.isdecimal():
                return JSONResponse({"detail": "content_length_required"}, 411)
            if len(length) > 6 or int(length) > 65536:
                return JSONResponse({"detail": "payload_too_large"}, 413)
            if (
                request.headers.get("content-type", "").split(";")[0].lower()
                != "application/json"
            ):
                return JSONResponse({"detail": "json_required"}, 415)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "invalid_request"}, 422)

    @app.get("/health")
    def health():
        return {
            "mode": "automatic" if runner else "work",
            "queue": queue.counts(),
            "worker_alive": runner.alive() if runner else None,
        }

    @app.post("/v1/jobs", status_code=202)
    def submit(
        body: Message,
        response: Response,
        idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9_.:-]{1,100}$")],
    ):
        try:
            uid, created = queue.submit(idempotency_key, body.message)
        except Conflict:
            raise HTTPException(409, "key_reused") from None
        except Full:
            raise HTTPException(
                429, "queue_full", headers={"Retry-After": "30"}
            ) from None
        if runner and created:
            runner.wake()
        if not created:
            response.status_code = 200
        response.headers["Location"] = f"/v1/jobs/{uid}"
        return {"id": uid, "created": created}

    @app.get("/v1/jobs/{uid}")
    def fetch(uid: UUID):
        job = queue.get(str(uid))
        if not job:
            raise HTTPException(404, "not_found")
        return job

    return app
