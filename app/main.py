"""Web layer: turns HTTP requests into calls on the Coach, and errors into replies."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app import logs, sources, store
from app.auth import FirebaseTokens, NotSignedIn, Tokens, bearer_token
from app.budget import Budget, FirestoreBudget, MemoryBudget
from app.coach import (
    Coach,
    DailyLimitReached,
    Limits,
    NoValidQuiz,
    QuizNotFound,
    SampleNotFound,
    UserLimitReached,
    VisitorLimitReached,
    WrongAnswerCount,
)
from app.config import settings
from app.gemini import Gemini

logs.setup()
logger = logging.getLogger("coach")

STATIC = Path(__file__).parent.parent / "static"

# Cloud Run reserves some paths ending in "z", so the health check is not /healthz.
# /api/health says the process is up. /api/ready also proves Firestore answers,
# because without Firestore every quiz is refused.
HEALTH_PATH = "/api/health"
READY_PATH = "/api/ready"
READY_CACHE_SECONDS = 30

# The public page is on Cloudflare and calls this service directly, so a slow quiz
# doesn't hit Cloudflare's time limit and visitors keep their own addresses.
PUBLIC_SITE = settings.public_site
CLOUD_RUN_URL = settings.api_url

# Guests can reach only these. They take nothing from the visitor for the model and
# make no model calls, so everything else under /api/ needs a sign-in by default.
GUEST_PATHS = {HEALTH_PATH, READY_PATH, "/api/grade"}
GUEST_PREFIX = "/api/samples/"

# No inline scripts or styles are allowed, so injected markup can't run code.
# Sign-in needs Firebase's code, Google's sign-in helper and Firebase's sign-in
# frame. The same policy is in static/_headers for the copy of the page on Cloudflare,
# which adds the API's address; a test checks that the two agree.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; style-src 'self'; img-src 'self' data:; "
    "script-src 'self' https://www.gstatic.com https://apis.google.com; "
    "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
    f"frame-src {settings.firebase_frame}; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

SITE_FILE_TYPES = {".css": "text/css", ".js": "text/javascript", ".html": "text/html", ".png": "image/png"}

# Browsers remember to use HTTPS for this address for a year.
STRICT_TRANSPORT = "max-age=31536000; includeSubDomains"


class Reader(Protocol):
    def read_link(self, link: str) -> str: ...
    def find_link(self, link: str) -> str: ...
    def read_pdf(self, data: bytes) -> str: ...


class TextRequest(BaseModel):
    text: str = Field(max_length=200_000)


class LinkRequest(BaseModel):
    link: str = Field(max_length=2_000)


class GradeRequest(BaseModel):
    quiz_id: str = Field(max_length=64)
    answers: list[str | None] = Field(max_length=20)


def needs_sign_in(path: str) -> bool:
    if not path.startswith("/api/"):
        return False
    return path not in GUEST_PATHS and not path.startswith(GUEST_PREFIX)


def visitor_of(request: Request) -> str:
    # Google adds the real address as the last entry. Earlier entries come from
    # the visitor's own request, so they can't be trusted.
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip()
    return last or (request.client.host if request.client else "unknown")


@contextmanager
def friendly_errors():
    """Turn known problems into plain messages. Never show internal details."""
    try:
        yield
    except HTTPException:
        raise
    except sources.TooLittleMaterial:
        raise HTTPException(422, "There isn't enough text to write questions from. Please use at least a few sentences.") from None
    except sources.FileTooLarge:
        raise HTTPException(413, "That file is too large. The limit is 5 MB.") from None
    except sources.UnsupportedFile:
        raise HTTPException(415, "Please use a PDF, Word (.docx), .txt or .md file.") from None
    except sources.BadLink:
        raise HTTPException(422, "That doesn't look like a public web address.") from None
    except sources.ModelBusy:
        raise HTTPException(503, "Google's AI service is busy right now. Please try again in a minute.") from None
    except sources.Unreadable:
        raise HTTPException(
            422, "Couldn't read that. Some sites block automated reading, so try copying the text and pasting it instead."
        ) from None
    except UserLimitReached:
        raise HTTPException(429, "You've used today's allowance. Please try again tomorrow.") from None
    except VisitorLimitReached:
        raise HTTPException(429, "You've made several quizzes in the last hour. Please try again a little later.") from None
    except DailyLimitReached:
        raise HTTPException(429, "Today's limit has been reached. Please try again tomorrow.") from None
    except NoValidQuiz:
        raise HTTPException(502, "The questions didn't pass the checks. Please try again.") from None
    except Exception:
        # Logged without the visitor's material, which must not reach the logs.
        logger.exception("quiz failed")
        raise HTTPException(502, "Couldn't write a quiz just now. Please try again.") from None


def on_cloud_run() -> bool:
    # Local runs have no Firestore unless asked for. Cloud Run sets K_SERVICE itself.
    return bool(os.environ.get("K_SERVICE")) or os.environ.get("USE_FIRESTORE") == "1"


def default_budget() -> Budget:
    return FirestoreBudget() if on_cloud_run() else MemoryBudget()


def default_coach(gemini: Gemini) -> Coach:
    limits = Limits()
    if not on_cloud_run():
        return Coach(gemini.write_questions, MemoryBudget(), limits, preparer=gemini)
    return Coach(
        gemini.write_questions,
        FirestoreBudget(daily_calls=settings.daily_model_calls),
        limits,
        preparer=gemini,
        quizzes=store.FirestoreQuizStore(limits.quiz_lifetime_seconds),
        visitors=store.FirestoreVisitorCounter(),
    )


class Readiness:
    """Remembers the last Firestore check for a short while, so a burst of health
    checks costs one read, not one each."""

    def __init__(self, check: Callable[[], None], clock: Callable[[], float] = time.monotonic):
        self._check = check
        self._clock = clock
        self._lock = threading.Lock()
        self._checked_at = float("-inf")
        self._ok = False

    def ready(self) -> bool:
        with self._lock:
            if self._clock() - self._checked_at < READY_CACHE_SECONDS:
                return self._ok
        try:
            self._check()
            ok = True
        except Exception:
            logger.exception("readiness check failed", extra={"event": "not_ready"})
            ok = False
        with self._lock:
            self._ok, self._checked_at = ok, self._clock()
        return ok


@contextmanager
def timed(kind: str) -> Iterator[None]:
    """Log one line per quiz request, with its outcome and time, for the dashboards."""
    started = time.monotonic()
    status = 200
    try:
        yield
    except HTTPException as error:
        status = error.status_code
        raise
    finally:
        logger.info(
            "quiz request finished",
            extra={
                "event": "quiz_request",
                "kind": kind,
                "status": status,
                "seconds": round(time.monotonic() - started, 2),
            },
        )


def create_app(
    coach: Coach | None = None,
    reader: Reader | None = None,
    tokens: Tokens | None = None,
    readiness: Readiness | None = None,
) -> FastAPI:
    gemini = Gemini()
    coach = coach or default_coach(gemini)
    reader = reader or gemini
    tokens = tokens or FirebaseTokens()
    readiness = readiness or Readiness(store.ping if on_cloud_run() else lambda: None)
    app = FastAPI(title="Enablement Coach", docs_url=None, redoc_url=None, openapi_url=None)

    # Runs before the request body is read, so a stranger's upload is never processed.
    @app.middleware("http")
    async def require_sign_in(request, call_next):
        if not needs_sign_in(request.url.path):
            return await call_next(request)
        try:
            token = bearer_token(request.headers.get("authorization", ""))
            # A worker thread, because the first check fetches Google's public keys.
            request.state.user = await run_in_threadpool(tokens.user_of, token)
        except NotSignedIn:
            return JSONResponse(
                {"detail": "Please sign in to use your own material."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        except Exception:
            logger.exception("couldn't check a sign-in")
            return JSONResponse(
                {"detail": "Sign-in can't be checked right now. Please try again in a minute."},
                status_code=503,
            )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["Strict-Transport-Security"] = STRICT_TRANSPORT
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    # Added last, so it runs first: every later line of a request carries its ID.
    @app.middleware("http")
    async def request_ids(request, call_next):
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if incoming.isalnum() and len(incoming) <= 64 else uuid.uuid4().hex
        rid_token = logs.request_id.set(rid)
        trace_token = logs.trace.set(
            logs.trace_of(request.headers.get("x-cloud-trace-context", ""), os.environ.get("GOOGLE_CLOUD_PROJECT"))
        )
        try:
            response: Response = await call_next(request)
        finally:
            logs.request_id.reset(rid_token)
            logs.trace.reset(trace_token)
        response.headers["X-Request-ID"] = rid
        return response

    # Browsers let only this site call the API from another address.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[PUBLIC_SITE],
        allow_methods=["GET", "POST"],
        allow_headers=["authorization", "content-type"],
        expose_headers=["x-request-id"],
    )

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(STATIC / "favicon.svg", media_type="image/svg+xml")

    # The same files Cloudflare serves, so staging is a whole site on its own. The list
    # is read once at startup, and a request can only pick a name from it, so no path
    # is ever built from what the visitor sent.
    site_files = {
        path.name: (path, SITE_FILE_TYPES[path.suffix]) for path in STATIC.iterdir() if path.suffix in SITE_FILE_TYPES and path.is_file()
    }

    @app.get("/{name}", include_in_schema=False)
    def static_file(name: str) -> FileResponse:
        if name not in site_files:
            raise HTTPException(404, "Not found.")
        path, media_type = site_files[name]
        return FileResponse(path, media_type=media_type)

    # The page's fonts, served from this site so no visitor's address goes to a font host.
    font_files = {path.name: path for path in (STATIC / "fonts").glob("*.woff2")}

    @app.get("/fonts/{name}", include_in_schema=False)
    def font_file(name: str) -> FileResponse:
        if name not in font_files:
            raise HTTPException(404, "Not found.")
        return FileResponse(font_files[name], media_type="font/woff2", headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get(HEALTH_PATH)
    def health() -> dict:
        return {"status": "ok", "version": settings.version, "environment": settings.environment}

    @app.get(READY_PATH)
    def ready() -> JSONResponse:
        if readiness.ready():
            return JSONResponse({"status": "ready", "version": settings.version})
        return JSONResponse({"status": "not ready"}, status_code=503)

    @app.get(GUEST_PREFIX + "{sample_id}")
    def sample(sample_id: str) -> dict:
        try:
            return coach.sample(sample_id)
        except SampleNotFound:
            raise HTTPException(404, "That sample isn't available.") from None

    # Plain `def`, not `async def`: FastAPI runs these on worker threads, so a
    # slow model call doesn't hold up other requests.
    @app.post("/api/quiz/text")
    def quiz_from_text(body: TextRequest, request: Request) -> dict:
        with timed("text"), friendly_errors():
            material = sources.clean_material(body.text)
            coach.check_visitor(visitor_of(request))
            return coach.quiz_from_material(material, request.state.user)

    @app.post("/api/quiz/link")
    def quiz_from_link(body: LinkRequest, request: Request) -> dict:
        with timed("link"), friendly_errors():
            link = sources.check_link(body.link)
            coach.check_visitor(visitor_of(request))
            text = coach.read_link(reader, link, request.state.user)
            return coach.quiz_from_material(sources.clean_material(text), request.state.user)

    @app.post("/api/quiz/file")
    def quiz_from_file(request: Request, file: UploadFile = File()) -> dict:
        with timed("file"), friendly_errors():
            name = file.filename or ""
            data = file.file.read(sources.MAX_FILE_BYTES + 1)
            kind = sources.kind_of_file(name, data)
            if kind == sources.PDF:
                coach.check_visitor(visitor_of(request))
                coach.spend_call(request.state.user)
                text = reader.read_pdf(data)
                if len(text.strip()) < sources.MIN_MATERIAL_CHARS:
                    raise sources.Unreadable()
            else:
                text = sources.text_from_file(name, data)
                sources.clean_material(text)
                coach.check_visitor(visitor_of(request))
            return coach.quiz_from_material(sources.clean_material(text), request.state.user)

    @app.post("/api/grade")
    def grade(body: GradeRequest) -> dict:
        try:
            return coach.grade(body.quiz_id, body.answers)
        except QuizNotFound:
            raise HTTPException(404, "This quiz has expired. Please start a new one.") from None
        except WrongAnswerCount:
            raise HTTPException(422, "Please send one answer for each question.") from None

    return app


app = create_app()
