import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

os.environ.setdefault("GHOSTQA_DISABLE_REAPER", "1")

SITE = Path(__file__).parent / "fixtures" / "site"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep test output clean
        pass


@pytest.fixture(scope="session")
def site_url():
    """A tiny static site on a random local port."""
    handler = functools.partial(_QuietHandler, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/index.html"
    server.shutdown()


@pytest.fixture
def session(site_url):
    from worker.browser.session import BrowserSession

    with BrowserSession(site_url) as s:
        s.navigate(site_url)
        s.drain_events()
        yield s


# --- platform (API) fixtures ------------------------------------------------------------------


@pytest.fixture
def env(tmp_path):
    import fakeredis
    from fastapi.testclient import TestClient
    from rq import Queue

    from ghostqa_api.db import get_db, session_factory
    from ghostqa_api.deps import queue_dep, redis_dep, storage_dep
    from ghostqa_api.main import app
    from ghostqa_api.models import Base
    from ghostqa_api.storage import MemoryStorage

    url = f"sqlite:///{tmp_path / 'ghostqa.db'}"
    sessions = session_factory(url)
    Base.metadata.create_all(sessions.kw["bind"])
    import ghostqa_api.live as live

    server = fakeredis.FakeServer()  # sync (API, worker) and async (live socket) clients share it
    redis = fakeredis.FakeRedis(server=server)
    saved = live.sessions, live.async_redis
    live.sessions = lambda: sessions
    live.async_redis = lambda: fakeredis.FakeAsyncRedis(server=server)
    queue = Queue("ghostqa", connection=redis)
    storage = MemoryStorage()

    def db_override():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides.update(
        {
            get_db: db_override,
            redis_dep: lambda: redis,
            queue_dep: lambda: queue,
            storage_dep: lambda: storage,
        }
    )
    with TestClient(app) as client:
        yield type(
            "Env", (), {"client": client, "sessions": sessions, "redis": redis, "queue": queue, "storage": storage}
        )
    app.dependency_overrides.clear()
    live.sessions, live.async_redis = saved


def signup(client, email="a@example.com"):
    r = client.post("/auth/register", json={"email": email, "name": "A", "password": "password123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def make_project(client, auth, url="http://shop.test"):
    r = client.post("/projects", json={"name": "Shop", "base_url": url}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()
