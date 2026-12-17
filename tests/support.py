"""Run from repository root after building the frontend. All complaints are synthetic."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
from playwright.sync_api import sync_playwright, expect

art = Path("tests/artifacts")
art.mkdir(exist_ok=True)
key = secrets.token_urlsafe()
env = dict(os.environ, FIXTRACE_DB=str(art / f"{uuid4()}.sqlite"), FIXTRACE_KEY=key)
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
headers = {"Authorization": "Bearer " + key}


@contextmanager
def server():
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app",
                             "--port", url.rsplit(":", 1)[1], "--log-level", "warning"], env=env)
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            for _ in range(120):
                assert proc.poll() is None
                try:
                    if client.get("/").status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError("Startup failed")
            yield client
    finally:
        proc.terminate()
        proc.wait()


def shot(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=art / (name+".png"), full_page=True)
