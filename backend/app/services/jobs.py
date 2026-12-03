"""In-process job runner: one sign job at a time."""
import logging
import threading
from sqlalchemy import select, update
from ..db import SessionLocal
from .. import models as m
from . import signer, notify, source_sync

log = logging.getLogger(__name__)
_run_lock = threading.Lock()
_threads: list[threading.Thread] = []
_tl = threading.Lock()


def create_job(db, kind: str, target_version_id: int | None = None) -> m.SignJob:
    job = m.SignJob(kind=kind, status="queued", target_version_id=target_version_id)
    db.add(job)
    db.commit()
    return job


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
                else:
                    signer.sign_version(db, db.get(m.AppVersion, job.target_version_id), logf)
                job.status = "succeeded"
            except Exception as e:  # noqa: BLE001
                db.rollback()
                job = db.get(m.SignJob, job_id)
                job.status, job.error = "failed", signer.redact(str(e))[:2000]
            job.finished_at = m.utcnow()
            db.commit()
            if job.status == "failed":
                notify.send("Sign job failed", f"Job {job.id} ({job.kind}) failed: {job.error}")
            elif job.kind == "resign_all":
                notify.send("Re-sign finished", f"Job {job.id}: all published apps re-signed")
        except Exception:  # noqa: BLE001
            log.exception("job %s crashed", job_id)
        finally:
            db.close()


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
