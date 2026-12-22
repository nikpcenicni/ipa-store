"""In-process job runner: one sign job at a time."""
import logging
import threading
from sqlalchemy import select, update
from ..config import settings
from ..db import SessionLocal
from .. import models as m
from . import signer, notify, source_sync, asc

log = logging.getLogger(__name__)
_run_lock = threading.Lock()
_threads: list[threading.Thread] = []
_tl = threading.Lock()


def create_job(db, kind: str, target_version_id: int | None = None) -> m.SignJob:
    job = m.SignJob(kind=kind, status="queued", target_version_id=target_version_id)
    db.add(job)
    db.commit()
    return job


def has_published(db) -> bool:
    return db.scalar(select(m.AppVersion.id).where(m.AppVersion.status == "published").limit(1)) is not None


def enqueue(db, kind: str) -> m.SignJob:
    job = create_job(db, kind)
    start(job.id)
    return job


def settings_asc_auto() -> bool:
    return settings.asc_enabled and settings.asc_auto_sync


def after_device_change(db) -> int | None:
    """Job to run after a device was approved. Returns its id (None if nothing to do)."""
    if settings_asc_auto():
        return enqueue(db, "apple_sync").id
    if has_published(db):
        return enqueue(db, "resign_all").id
    return None


def start(job_id: int):
    t = threading.Thread(target=_run, args=(job_id,), daemon=True, name=f"job-{job_id}")
    with _tl:
        _threads[:] = [x for x in _threads if x.is_alive()]
        _threads.append(t)
    t.start()


def wait_all(timeout: float = 30.0) -> bool:
    with _tl:
        ts = list(_threads)
    for t in ts:
        t.join(timeout)
    return not any(t.is_alive() for t in ts)


def _run(job_id: int):
    with _run_lock:
        db = SessionLocal()
        try:
            job = db.get(m.SignJob, job_id)
            job.status, job.started_at = "running", m.utcnow()
            db.commit()

            def logf(line: str):
                job.log = (job.log or "") + signer.redact(line) + "\n"
                db.commit()

            try:
                if job.kind == "resign_all":
                    ids = db.scalars(select(m.AppVersion.id).where(m.AppVersion.status == "published")).all()
                    logf(f"re-signing {len(ids)} published version(s)")
                    failed = 0
                    for vid in ids:
                        try:
                            signer.sign_version(db, db.get(m.AppVersion, vid), logf)
                        except Exception as e:  # noqa: BLE001
                            failed += 1
                            logf(f"version {vid} failed: {e}")
                    if failed:
                        raise signer.SignError(f"{failed} of {len(ids)} version(s) failed")
                elif job.kind == "apple_sync":
                    n = asc.sync(db, logf)
                    logf(f"Apple sync done: profile covers {n} device(s)")
                elif job.kind == "apple_certificate":
                    asc.generate_certificate(db, logf)
                else:
                    job.target_version_id = signer.sign_version(db, db.get(m.AppVersion, job.target_version_id), logf).id
                job.status = "succeeded"
            except Exception as e:  # noqa: BLE001
                db.rollback()
                job = db.get(m.SignJob, job_id)
                job.status, job.error = "failed", signer.redact(str(e))[:2000]
            job.finished_at = m.utcnow()
            db.commit()
            if job.kind == "sign" and job.auto:
                try:
                    from . import autosync
                    autosync.after_sign(db, job, logf)
                except Exception as e:  # noqa: BLE001  (signing succeeded; only the follow-up failed)
                    db.rollback()
                    log.exception("automatic follow-up of job %s failed", job_id)
                    job = db.get(m.SignJob, job_id)
                    logf(f"automatic publish failed: {e}")
                    notify.send("Automatic publish failed", f"Job {job.id}: {signer.redact(str(e))[:500]}")
            _chain(db, job, logf)
            if job.status == "failed":
                auto = " (queued automatically after a source sync)" if job.auto else ""
                notify.send("Sign job failed", f"Job {job.id} ({job.kind}){auto} failed: {job.error}")
            elif job.kind == "resign_all":
                notify.send("Re-sign finished", f"Job {job.id}: all published apps re-signed")
        except Exception:  # noqa: BLE001
            log.exception("job %s crashed", job_id)
        finally:
            db.close()


def _chain(db, job: m.SignJob, logf):
    """apple_certificate -> apple_sync -> resign_all. A failed sync still re-signs (rule: approval
    always ends in a re-sign); a failed certificate job stops the chain."""
    nxt = None
    if job.kind == "apple_certificate" and job.status == "succeeded":
        nxt = "apple_sync"
    elif job.kind == "apple_sync" and has_published(db):
        nxt = "resign_all"
    if nxt:
        follow = create_job(db, nxt)
        job.log = (job.log or "") + f"queued {nxt} job {follow.id}\n"
        db.commit()
        start(follow.id)


def recover_stuck():
    """On startup: anything left running/queued by a previous process is failed."""
    db = SessionLocal()
    try:
        db.execute(update(m.SignJob).where(m.SignJob.status.in_(("queued", "running")))
                   .values(status="failed", error="interrupted by restart", finished_at=m.utcnow()))
        db.execute(update(m.AppVersion).where(m.AppVersion.status.in_(("downloading", "signing")))
                   .values(status="new", error="interrupted by restart"))
        db.commit()
    finally:
        db.close()
