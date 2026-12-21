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
    eng = get_engine()
    models.Base.metadata.create_all(eng)
    add_missing_columns(eng, models.Base.metadata)


def add_missing_columns(eng, metadata):
    """create_all never alters existing tables, so add columns introduced since the table was created.
    Only nullable columns without a server default are added (the ones new releases may introduce)."""
    from sqlalchemy import inspect, text
    insp = inspect(eng)
    with eng.begin() as conn:
        for table in metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                if not col.nullable or col.server_default is not None:
                    raise RuntimeError(f"cannot add non-nullable column {table.name}.{col.name}")
                ddl = col.type.compile(dialect=eng.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))
