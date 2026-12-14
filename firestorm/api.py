"""Authenticated HTTP API for customer-facing FIRESTORM job operations."""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from agents.policy_agent import validate_target
from firestorm.config import Settings
from firestorm.service import (
    AuthenticationError,
    AuthorizationError,
    JobNotFoundError,
    TenantJobService,
)

MAX_REQUEST_BODY_BYTES = 16_384


class JobSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    provider: str | None = Field(default=None, min_length=1, max_length=64)


def _job_payload(job: Any) -> dict[str, Any]:
    record = asdict(job)
    # Internal ownership and worker lease details are never part of the public API.
    for field in ("tenant_id", "worker_id", "heartbeat_at", "lease_expires_at", "lease_version"):
        record.pop(field, None)
    return record


class RequestBodyLimitMiddleware:
    """Bound request bodies, including chunked requests without Content-Length."""

    def __init__(self, app, limit: int = MAX_REQUEST_BODY_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            body.extend(message.get("body", b""))
            if len(body) > self.limit:
                response = JSONResponse(
                    status_code=413,
                    content={"error": {"code": "request_too_large",
                                       "message": "Request body exceeds 16 KiB"}},
                )
                await response(scope, receive, send)
                return
            more_body = message.get("more_body", False)

        delivered = False

        async def replay_body():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_body, send)


def create_app(database_path: str | Path = "data/firestorm_jobs.sqlite3") -> FastAPI:
    """Build an API application; database location is supplied by the operator."""
    app = FastAPI(
        title="FIRESTORM API",
        version="0.1.0",
        description="Tenant-authenticated job submission and status API.",
    )
    app.state.service = TenantJobService(str(database_path))
    app.add_middleware(RequestBodyLimitMiddleware)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(AuthenticationError)
    async def authentication_error(_request: Request, _exc: AuthenticationError):
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"error": {"code": "unauthorized", "message": "Valid API credentials required"}},
        )

    @app.exception_handler(AuthorizationError)
    async def authorization_error(_request: Request, _exc: AuthorizationError):
        return JSONResponse(
            status_code=403,
            content={"error": {"code": "forbidden", "message": "API key lacks the required permission"}},
        )

    @app.exception_handler(JobNotFoundError)
    async def job_not_found(_request: Request, _exc: JobNotFoundError):
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Job not found"}},
        )

    def credential(authorization: str | None) -> str:
        if not authorization:
            raise AuthenticationError("Missing API credentials")
        scheme, separator, value = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not value.strip():
            raise AuthenticationError("Invalid authorization header")
        return value.strip()

    @app.get("/health", tags=["operations"])
    def health():
        return {"status": "ok", "service": "firestorm"}

    @app.post("/v1/jobs", status_code=202, tags=["jobs"])
    def submit_job(payload: JobSubmission, authorization: str | None = Header(default=None)):
        api_key = credential(authorization)
        try:
            validate_target(payload.url, max_url_length=Settings.from_env().max_url_length)
            job = app.state.service.submit_job(api_key, payload.url, payload.provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"job": _job_payload(job)}

    @app.get("/v1/jobs", tags=["jobs"])
    def list_jobs(
        authorization: str | None = Header(default=None),
        limit: int = Query(default=100, ge=1, le=1000),
    ):
        jobs = app.state.service.list_jobs(credential(authorization), limit=limit)
        return {"jobs": [_job_payload(job) for job in jobs], "count": len(jobs)}

    @app.get("/v1/jobs/{job_id}", tags=["jobs"])
    def get_job(job_id: str, authorization: str | None = Header(default=None)):
        job = app.state.service.get_job(credential(authorization), job_id)
        return {"job": _job_payload(job)}

    @app.delete("/v1/jobs/{job_id}", status_code=202, tags=["jobs"])
    def cancel_job(job_id: str, authorization: str | None = Header(default=None)):
        app.state.service.cancel_job(credential(authorization), job_id)
        return {"job_id": job_id, "status": "cancellation_requested"}

    return app
