"""Source automation: the background sync scheduler (SOURCE_SYNC_HOURS) and per-source auto sign / auto publish.

See docs/api-contract.md › Sources › Automatic sync, Automatic sign and publish.
"""
import logging
import threading
from datetime import datetime, timedelta
from sqlalchemy import func, select, update
from ..config import settings
from ..db import SessionLocal
from .. import models as m
from . import audit, notify, publish, source_sync, versions as vsort

log = logging.getLogger(__name__)
FIRST_DELAY = 300  # seconds after start-up before the first round
RETRY_DELAY = 600  # seconds before trying a skipped round again

_lock = threading.Lock()
_stop: threading.Event | None = None
_thread: threading.Thread | None = None
_next_at: datetime | None = None


# ---------------------------------------------------------------- auto sign / publish

def sync(db, source: m.Source) -> dict:
    """source_sync.sync_source, then queue automatic signing. Raises what sync_source raises."""
    since = db.scalar(select(func.max(m.AppVersion.id))) or 0
    result = source_sync.sync_source(db, source)
    try:
        result["auto_sign_jobs"] = after_sync(db, source, since)
    except Exception:  # noqa: BLE001  (the sync itself succeeded)
        db.rollback()
        log.exception("automatic signing after syncing source %s failed", source.id)
        result["auto_sign_jobs"] = []
    return result


def after_sync(db, source: m.Source, since_id: int) -> list[int]:
    """Queue a sign job for each app whose newest version arrived in this sync (ids above since_id)."""
    from . import jobs
    if not source.auto_sign:
        return []
    mode = "publish" if source.auto_publish else "sign"
    app_ids = sorted(set(db.scalars(select(m.AppVersion.app_id).where(
        m.AppVersion.id > since_id, m.AppVersion.source_id == source.id))))
    queued, names = [], []
    for app_id in app_ids:
        vs = db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == app_id)).all()
        newest = vsort.newest_first(vs)[0] if vs else None
        if newest is None or newest.id <= since_id or newest.source_id != source.id or newest.status != "new":
            continue
        if db.scalar(select(m.SignJob.id).where(m.SignJob.target_version_id == newest.id,
                                                m.SignJob.status.in_(("queued", "running"))).limit(1)):
            continue
        job = m.SignJob(kind="sign", status="queued", target_version_id=newest.id, auto=mode)
        db.add(job)
        db.commit()
        audit.record(db, None, f"version.auto_{mode}", str(newest.id), f"source {source.id}, job {job.id}")
        jobs.start(job.id)
        queued.append(job.id)
        names.append(f"{newest.app.name or newest.app.bundle_id} {newest.version}")
    if queued:
        what = "signing and publishing" if mode == "publish" else "signing"
        notify.send("New versions queued automatically",
                    f"Queued for {what} from {source.name}: " + ", ".join(names))
    return queued


def after_sign(db, job: m.SignJob, logf):
    """Called by the job runner when a sign job queued by automation has finished."""
    v = db.get(m.AppVersion, job.target_version_id) if job.target_version_id else None
    if v is None or job.status != "succeeded":
        return  # failures are notified by the job runner
    name = f"{v.app.name or v.app.bundle_id} {v.version}"
    if job.auto != "publish":
        notify.send("New version signed automatically", f"{name} is signed and ready to publish (job {job.id})")
        return
    if v.status != "signed":
        logf(f"not published automatically: version is {v.status}")
        notify.send("Automatic publish skipped", f"{name} was signed but not published: it is {v.status}")
        return
    live = db.scalar(select(m.AppVersion).where(m.AppVersion.app_id == v.app_id,
                                                m.AppVersion.status == "published").limit(1))
    if live is not None and vsort.sort_key(live) > vsort.sort_key(v):
        logf(f"not published automatically: {live.version} is already published and newer")
        notify.send("Automatic publish skipped",
                    f"{name} was signed but not published: {live.version} is already live and newer")
        return
    publish.publish(db, v)
    audit.record(db, None, "version.publish", str(v.id), f"automatic, job {job.id}")
    logf(f"published version {v.id} automatically")
    notify.send("New version published automatically", f"{name} is now live (job {job.id})")


# ---------------------------------------------------------------- scheduler

def next_run_at() -> datetime | None:
    with _lock:
        alive = _thread is not None and _thread.is_alive()
        return _next_at if alive else None


def _set_next(at: datetime | None):
    global _next_at
    with _lock:
        _next_at = at


def jobs_busy(db) -> bool:
    return db.scalar(select(m.SignJob.id).where(m.SignJob.status.in_(("queued", "running"))).limit(1)) is not None


def run_round(stop: threading.Event | None = None) -> dict | None:
    """Sync every source once. None = skipped because a job is queued or running."""
    db = SessionLocal()
    try:
        if jobs_busy(db):
            log.info("automatic source sync skipped: a job is queued or running")
            return None
        ids = db.scalars(select(m.Source.id).order_by(m.Source.id)).all()
    finally:
        db.close()
    ok = failed = 0
    for sid in ids:
        if stop is not None and stop.is_set():
            break
        db = SessionLocal()
        try:
            s = db.get(m.Source, sid)
            if s is None:
                continue
            try:
                sync(db, s)
                ok += 1
            except Exception as e:  # noqa: BLE001  (recorded in last_status by sync_source)
                db.rollback()
                failed += 1
                log.warning("automatic sync of source %s failed: %s", sid, e)
            try:
                db.execute(update(m.Source).where(m.Source.id == sid).values(last_auto_sync_at=m.utcnow()))
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("cannot record the automatic sync of source %s", sid)
        finally:
            db.close()
    log.info("automatic source sync: %d synced, %d failed", ok, failed)
    return {"synced": ok, "failed": failed}


def _loop(stop: threading.Event, interval: int):
    delay = min(FIRST_DELAY, interval)
    while True:
        _set_next(m.utcnow() + timedelta(seconds=delay))
        if stop.wait(delay):
            break
        try:
            delay = interval if run_round(stop) is not None else min(RETRY_DELAY, interval)
        except Exception:  # never let the scheduler die  # noqa: BLE001
            log.exception("automatic source sync failed")
            delay = interval


def start_scheduler() -> bool:
    """Start the background sync unless SOURCE_SYNC_HOURS=0. Safe to call more than once."""
    global _thread, _stop
    hours = settings.source_sync_hours
    with _lock:
        if hours <= 0 or (_thread is not None and _thread.is_alive()):
            return False
        _stop = threading.Event()
        _thread = threading.Thread(target=_loop, args=(_stop, hours * 3600), daemon=True, name="source-sync")
        _thread.start()
    return True


def stop_scheduler(timeout: float = 5.0):
    global _thread, _next_at
    with _lock:
        t, ev = _thread, _stop
    if ev is not None:
        ev.set()
    if t is not None:
        t.join(timeout)
    with _lock:
        if _thread is t:
            _thread, _next_at = None, None
