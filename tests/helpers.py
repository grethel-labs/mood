"""Building the application for tests, and running it as a real server."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

from mood.api import create_app
from mood.config import Config
from mood.store import Store

PUBLIC = "https://mood.example.test:8446"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def make(tmp_path: Path, **settings: Any) -> tuple[FastAPI, Store]:
    clock = settings.pop("clock", Clock())
    transport = settings.pop("oidc_transport", None)
    photos = settings.pop("photos", None)
    config = replace(Config(data_dir=tmp_path, public_url=PUBLIC), **settings)
    store = Store(config.database, clock=clock)
    app = create_app(config, store, run_scheduler=False, oidc_transport=transport, photos=photos)
    return app, store


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


@contextmanager
def running(app: FastAPI, **extra: Any) -> Iterator[str]:
    """The application served by uvicorn in a thread; yields its base address."""
    port = free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        lifespan="on",
        timeout_graceful_shutdown=2,
        **extra,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the test server did not start")
        time.sleep(0.02)
    scheme = "https" if "ssl_certfile" in extra else "http"
    try:
        yield f"{scheme}://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
