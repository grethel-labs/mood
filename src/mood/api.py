"""The HTTP API, the sign-in of people and the small page."""

from __future__ import annotations

import asyncio
import contextlib
import html
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    StreamingResponse,
)
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mood import scheduler
from mood.auth import SESSION_COOKIE, identify, require
from mood.config import Config
from mood.hub import Hub
from mood.oidc import OidcClient, OidcError
from mood.palette import MEDIA_TYPE, InvalidError, check_scope, load_palette
from mood.schedule import DEFAULT_RULES, check_rules
from mood.store import Store, StoreFullError
from mood.text import one_line
from mood.wallpapers import DEFAULT_SELECTION, Photos, check_selection, choose

log = logging.getLogger("mood.api")
MAX_BODY = 8 * 1024
MAX_WAIT = 60
KEEPALIVE = 15.0
SIGNIN_COOKIE = "mood_signin"
OPSTEND_CLIENT = "opstend"
JSON_TYPES = ("application/json", MEDIA_TYPE)
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _etag(revision: int) -> str:
    return f'"{revision}"'


def _mood_response(doc: dict[str, Any], status: int = 200) -> Response:
    return Response(
        json.dumps(doc),
        status_code=status,
        media_type=MEDIA_TYPE,
        headers={"ETag": _etag(doc["revision"]), "Cache-Control": "no-store"},
    )


def _not_modified(revision: int) -> Response:
    return Response(status_code=304, headers={"ETag": _etag(revision), "Cache-Control": "no-store"})


async def _json_body(request: Request) -> Any:
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in JSON_TYPES:
        raise HTTPException(415, "send JSON (application/json)")
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413, f"at most {MAX_BODY} bytes")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise HTTPException(400, "the body is not JSON") from exc


def _scope(name: str) -> str:
    try:
        return check_scope(name)
    except InvalidError as exc:
        raise HTTPException(400, str(exc)) from exc


class Guard:
    """Refuses large bodies early and adds the security headers to every answer. Plain
    ASGI, so that event streams pass through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        length = headers.get(b"content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY):
            response = JSONResponse({"detail": f"at most {MAX_BODY} bytes"}, status_code=413)
            await response(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                found = MutableHeaders(scope=message)
                found["X-Content-Type-Options"] = "nosniff"
                found["X-Frame-Options"] = "DENY"
                found["Referrer-Policy"] = "no-referrer"
                if "content-security-policy" not in found:
                    found["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
            await send(message)

        await self.app(scope, receive, send_with_headers)


@dataclass
class Service:
    """What every route needs; kept on ``app.state.service``."""

    config: Config
    store: Store
    hub: Hub
    oidc: OidcClient | None
    photos: Photos

    def selection(self) -> dict[str, Any]:
        return self.store.wallpapers() or DEFAULT_SELECTION


def _service(request: Request) -> Service:
    found: Service = request.app.state.service
    return found


def _read(request: Request) -> Service:
    service = _service(request)
    require(request, service.store, service.config, write=False)
    return service


router = APIRouter()


# -- health and who -----------------------------------------------------------------------


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/v1/me")
def me(request: Request) -> dict[str, Any]:
    service = _service(request)
    who = identify(request, service.store, service.config)
    return {
        "kind": who.kind,
        "name": who.name,
        "read": who.read,
        "write": who.write,
        "sign_in": service.oidc is not None,
    }


# -- the mood -----------------------------------------------------------------------------


@router.get("/v1/palette")
def palette(request: Request) -> dict[str, Any]:
    _read(request)
    return load_palette()


@router.get("/v1/scopes")
def scopes(request: Request) -> dict[str, Any]:
    return {"scopes": _read(request).store.scopes()}


async def _long_poll(service: Service, scope: str, after: int, wait: int) -> Response:
    deadline = time.monotonic() + wait
    seen = service.hub.generation
    doc = service.store.mood(scope)
    while doc["revision"] <= after:
        left = deadline - time.monotonic()
        if left <= 0:
            return _not_modified(doc["revision"])
        seen = await service.hub.wait(seen, left)
        doc = service.store.mood(scope)
    return _mood_response(doc)


@router.get("/v1/scopes/{scope}/mood")
async def get_mood(
    request: Request,
    scope: str,
    wait: int = Query(0, ge=0, le=MAX_WAIT),
    after: int | None = None,
) -> Response:
    service = _read(request)
    _scope(scope)
    if after is not None and wait > 0:
        return await _long_poll(service, scope, after, wait)
    doc = service.store.mood(scope)
    if request.headers.get("if-none-match") == _etag(doc["revision"]):
        return _not_modified(doc["revision"])
    return _mood_response(doc)


@router.put("/v1/scopes/{scope}/mood")
async def put_mood(request: Request, scope: str) -> Response:
    service = _service(request)
    who = require(request, service.store, service.config, write=True)
    _scope(scope)
    choice = await _json_body(request)
    expected = request.headers.get("if-match")
    if expected is not None and expected != _etag(service.store.mood(scope)["revision"]):
        raise HTTPException(412, "the mood changed in the meantime")
    try:
        doc = service.store.set(scope, choice)
    except InvalidError as exc:
        raise HTTPException(400, str(exc)) from exc
    except StoreFullError as exc:
        raise HTTPException(409, str(exc)) from exc
    log.info("%s %s set %s to %s", who.kind, one_line(who.name), one_line(scope), doc["id"])
    await service.hub.publish()
    return _mood_response(doc)


@router.delete("/v1/scopes/{scope}/mood")
async def follow_home(request: Request, scope: str) -> Response:
    service = _service(request)
    who = require(request, service.store, service.config, write=True)
    _scope(scope)
    try:
        doc = service.store.follow_home(scope)
    except InvalidError as exc:
        raise HTTPException(400, str(exc)) from exc
    log.info("%s %s let %s follow home", who.kind, one_line(who.name), one_line(scope))
    await service.hub.publish()
    return _mood_response(doc)


async def _stream(service: Service, scope: str) -> AsyncIterator[str]:
    """The current mood, then every change of it, with a comment now and then so that
    the connection stays open. Starlette ends this generator when the client goes away."""
    hub = service.hub
    try:
        last = -1
        seen = hub.generation
        while True:
            doc = service.store.mood(scope)
            if doc["revision"] > last:
                last = doc["revision"]
                yield f"event: mood\nid: {last}\ndata: {json.dumps(doc)}\n\n"
            before = seen
            seen = await hub.wait(seen, KEEPALIVE)
            if seen == before:
                yield ": keep-alive\n\n"
    finally:
        hub.streams -= 1


@router.get("/v1/scopes/{scope}/events")
async def events(request: Request, scope: str) -> StreamingResponse:
    service = _read(request)
    _scope(scope)
    if service.hub.streams >= service.hub.max_streams:
        raise HTTPException(503, "too many open event streams")
    service.hub.streams += 1
    return StreamingResponse(
        _stream(service, scope),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


# -- schedule -----------------------------------------------------------------------------


@router.get("/v1/schedules")
def get_schedules(request: Request) -> dict[str, Any]:
    service = _read(request)
    return {"time_zone": service.config.time_zone, "rules": service.store.schedule() or []}


@router.put("/v1/schedules")
async def put_schedules(request: Request) -> dict[str, Any]:
    service = _service(request)
    who = require(request, service.store, service.config, write=True)
    body = await _json_body(request)
    if not isinstance(body, dict) or set(body) != {"rules"}:
        raise HTTPException(400, 'send {"rules": [...]}')
    try:
        rules = check_rules(body["rules"])
    except InvalidError as exc:
        raise HTTPException(400, str(exc)) from exc
    service.store.set_schedule(rules)
    log.info("%s %s set the schedule (%d rules)", who.kind, one_line(who.name), len(rules))
    return {"time_zone": service.config.time_zone, "rules": rules}


# -- wallpapers ---------------------------------------------------------------------------


@router.get("/v1/wallpapers")
def get_wallpapers(request: Request) -> dict[str, Any]:
    service = _read(request)
    photos = service.photos
    return {
        **service.selection(),
        "licence": photos.manifest()["licence"],
        "photos": {
            mood: {
                "installed": photos.available(mood),
                "photographer": entry["photographer"],
                "source": entry["source"],
            }
            for mood, entry in photos.manifest()["photos"].items()
        },
    }


@router.put("/v1/wallpapers")
async def put_wallpapers(request: Request) -> dict[str, Any]:
    service = _service(request)
    who = require(request, service.store, service.config, write=True)
    try:
        selection = check_selection(await _json_body(request))
    except InvalidError as exc:
        raise HTTPException(400, str(exc)) from exc
    service.store.set_wallpapers(selection)
    log.info("%s %s set the wallpaper sources", who.kind, one_line(who.name))
    return selection


@router.get("/v1/scopes/{scope}/wallpaper")
def get_wallpaper(request: Request, scope: str) -> dict[str, Any]:
    service = _read(request)
    _scope(scope)
    doc = service.store.mood(scope)
    chosen = choose(service.selection(), doc["id"], service.photos)
    return {"scope": scope, "mood": doc["id"], "revision": doc["revision"], **chosen}


@router.get("/v1/photos/{name}")
def get_photo(request: Request, name: str) -> Response:
    service = _read(request)
    mood = name.removesuffix(".jpg")
    entry = service.photos.entry(mood)
    path = service.photos.path(mood)
    if entry is None or path is None or name != entry["file"] or not service.photos.available(mood):
        raise HTTPException(404, "no such photo here")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"ETag": f'"{entry["sha256"]}"', "Cache-Control": "private, max-age=86400"},
    )


# -- sign-in of people --------------------------------------------------------------------


def _secure_cookie(response: Response, name: str, value: str, path: str, age: int) -> None:
    response.set_cookie(
        name, value, max_age=age, path=path, secure=True, httponly=True, samesite="lax"
    )


def _refusal(reason: str, status: int) -> PlainTextResponse:
    return PlainTextResponse(f"Sign-in did not work: {reason}\n", status_code=status)


def _signin(request: Request) -> tuple[Service, OidcClient]:
    service = _service(request)
    if service.oidc is None:
        raise HTTPException(404, "sign-in is not set up")
    return service, service.oidc


@router.get("/auth/login")
async def login(request: Request) -> Response:
    _, oidc = _signin(request)
    try:
        url, browser = await oidc.start()
    except OidcError as exc:
        return _refusal(exc.reason, 502)
    response = RedirectResponse(url, status_code=303)
    _secure_cookie(response, SIGNIN_COOKIE, browser, "/auth", 600)
    return response


@router.get("/auth/callback")
async def callback(request: Request, state: str = "", code: str = "", error: str = "") -> Response:
    service, oidc = _signin(request)
    config = service.config
    if error or not state or not code:
        return _refusal("the identity provider did not sign you in", 400)
    try:
        claims = await oidc.finish(state, code, request.cookies.get(SIGNIN_COOKIE, ""))
    except OidcError as exc:
        return _refusal(exc.reason, 400)
    if not oidc.member(claims):
        log.info("sign-in refused: not in %s", config.editors_group)
        return PlainTextResponse(
            f"You are signed in at the identity provider, but not in the group "
            f"{html.escape(config.editors_group)} that may change the mood.\n",
            status_code=403,
        )
    name = oidc.display_name(claims)
    session = service.store.add_session(str(claims["sub"]), name, config.session_hours)
    log.info("person %s signed in", one_line(name))
    response = RedirectResponse("/", status_code=303)
    _secure_cookie(response, SESSION_COOKIE, session, "/", int(config.session_hours * 3600))
    response.delete_cookie(SIGNIN_COOKIE, path="/auth", secure=True, httponly=True)
    return response


@router.post("/auth/logout")
def logout(request: Request) -> Response:
    service = _service(request)
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        if request.headers.get("origin") != service.config.origin:
            raise HTTPException(403, "sign out from the service's own page")
        service.store.end_session(cookie)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True)
    return response


# -- the page -----------------------------------------------------------------------------


def _web(path: str) -> Callable[[], Response]:
    file, media = WEB_FILES[path]
    content = resources.files("mood").joinpath(f"web/{file}").read_bytes()

    def serve() -> Response:
        return Response(
            content,
            media_type=media,
            headers={"Content-Security-Policy": PAGE_POLICY, "Cache-Control": "no-cache"},
        )

    return serve


for _path in WEB_FILES:
    router.get(_path, include_in_schema=False)(_web(_path))


async def _invalid_request(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": "invalid request parameters"}, status_code=400)


def create_app(
    config: Config,
    store: Store,
    *,
    run_scheduler: bool = True,
    clock: Callable[[], datetime] = _now,
    oidc_transport: httpx.AsyncBaseTransport | None = None,
    photos: Photos | None = None,
) -> FastAPI:
    oidc = None
    if config.oidc is not None:
        oidc = OidcClient(
            config.oidc, config.public_url, config.editors_group, transport=oidc_transport
        )
    service = Service(config, store, Hub(), oidc, photos or Photos(config.data_dir / "photos"))
    if store.schedule() is None:
        store.set_schedule(DEFAULT_RULES)
    if config.opstend_token:
        store.ensure_token(OPSTEND_CLIENT, config.opstend_token, "write")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = None
        if run_scheduler:
            task = asyncio.create_task(scheduler.run(store, service.hub, config.zone, clock))
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="mood", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.service = service
    app.state.hub = service.hub
    app.add_middleware(Guard)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.include_router(router)
    return app
