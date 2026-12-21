import os
import threading
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from .config import settings

_lock = threading.Lock()
_engine = None
_factory = None


def get_engine():
    global _engine, _factory
    with _lock:
        if _engine is None:
            url = settings.database_url
            kwargs = {}
            if url.startswith("sqlite"):
                kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
                path = url.split("///", 1)[-1]
                if path and path != ":memory:":
                    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            _engine = create_engine(url, **kwargs)
            if url.startswith("sqlite"):
                @event.listens_for(_engine, "connect")
                def _pragmas(conn, _):
                    cur = conn.cursor()
                    cur.execute("PRAGMA foreign_keys=ON")
                    cur.execute("PRAGMA journal_mode=WAL")
                    cur.close()
            _factory = sessionmaker(bind=_engine, expire_on_commit=False)
        return _engine


def reset_engine():
    """Dispose the engine so the next use re-reads DATABASE_URL (tests)."""
    global _engine, _factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _factory = None


def SessionLocal() -> Session:
    get_engine()
    return _factory()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from . import models
    models.Base.metadata.create_all(get_engine())
