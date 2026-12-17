"""PolicyLens review API assembly, browser protections, and error handling."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.routers.policies import router as policy_router
from app.routers.operations import router as operations_router
from app.routers.workspace_copilot import router as workspace_copilot_router
from .routers import case_intake, cases, copilot, documents, information_requests, intakes, review, sessions


@asynccontextmanager
async def lifespan(application):
    from app.database.session import get_session
    from app.services.deepeval_jobs import recover

    # The demo runs a single API process. Never retry an interrupted paid request.
    sessions = application.dependency_overrides.get(get_session, get_session)
    for db in sessions():
        recover(db)
        db.commit()
    yield


app = FastAPI(title="PolicyLens review API", lifespan=lifespan)
app.include_router(policy_router)
app.include_router(operations_router)
app.include_router(workspace_copilot_router)
app.include_router(sessions.router)
app.include_router(intakes.router)
app.include_router(cases.router)
app.include_router(information_requests.router)
app.include_router(case_intake.router)
app.include_router(documents.router)
app.include_router(review.router)
app.include_router(copilot.router)

DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def browser_boundary(request: Request, call_next):
    origins = {origin.strip() for origin in os.getenv("POLICYLENS_ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")}
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and (
        request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin not in origins)
    ):
        response = JSONResponse({"detail": "cross_origin_request"}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    if response.headers.get("Content-Type", "").startswith("text/event-stream"):
        response.headers["Cache-Control"] += ", no-transform"
    response.headers["Vary"] = "Cookie"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if response.headers.get("Content-Type", "").startswith("application/pdf"):
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'")
    return response


@app.exception_handler(RequestValidationError)
async def _invalid_input(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "invalid_request"}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def _database_unavailable(_request: Request, _error: SQLAlchemyError) -> JSONResponse:
    # A DB driver exception can include bound values from a clinical request.
    return JSONResponse({"detail": "database_unavailable"}, status_code=503)
