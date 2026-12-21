from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from ..db import get_db, SessionLocal
from ..deps import admin_deps
from .. import models as m
from ..services import audit

router = APIRouter(prefix="/api/admin", dependencies=admin_deps)
CSV_BATCH = 500


def _query(action: str, actor: str, q: str, since: str, until: str):
    try:
        return audit.query(action, actor, q, since, until)
    except audit.BadFilter as e:
        raise HTTPException(400, str(e))


@router.get("/audit")
def list_audit(action: str = "", actor: str = "", q: str = "", since: str = "", until: str = "",
               before: int | None = None, limit: int = 50, db: Session = Depends(get_db)):
    limit = max(1, min(limit, 200))
    stmt = _query(action, actor, q, since, until)
    if before is not None:
        stmt = stmt.where(m.AuditLog.id < before)
    rows = db.execute(stmt.limit(limit + 1)).all()
    items = [audit.entry_out(*r) for r in rows[:limit]]
    return {"items": items, "next_before": items[-1]["id"] if len(rows) > limit else None}


@router.get("/audit.csv")
def export_audit(action: str = "", actor: str = "", q: str = "", since: str = "", until: str = ""):
    stmt = _query(action, actor, q, since, until)  # validate before the 200 is sent

    def lines():
        yield audit.csv_line(audit.CSV_HEADER)
        db = SessionLocal()  # its own session: the response outlives the request's dependencies
        try:
            before = None
            while True:
                page = stmt if before is None else stmt.where(m.AuditLog.id < before)
                rows = db.execute(page.limit(CSV_BATCH)).all()
                for r in rows:
                    yield audit.csv_line(audit.csv_values(audit.entry_out(*r)))
                if len(rows) < CSV_BATCH:
                    break
                before = rows[-1][0].id
        finally:
            db.close()

    return StreamingResponse(lines(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="audit-log.csv"', "Cache-Control": "no-store"})
