"""Reviews and issue reports (docs/api-contract.md › Reviews and issue reports)."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import admin_deps, api_deps, require_user
from .. import models as m, schemas
from ..services import audit, notify
from .user_api import published_version

router = APIRouter(prefix="/api", dependencies=api_deps)
admin_router = APIRouter(prefix="/api/admin", dependencies=admin_deps)

REPORT_KINDS = ("wont-install", "crashes", "feature-broken", "outdated", "other")
MAX_OPEN_REPORTS = 10


class ReviewIn(BaseModel):
    rating: int
    text: str | None = None


class ReportIn(BaseModel):
    kind: str
    text: str


class ResolveIn(BaseModel):
    note: str | None = None


def _published(db, app_id: int) -> tuple[m.App, m.AppVersion]:
    a = db.get(m.App, app_id)
    pv = published_version(db, app_id) if a else None
    if pv is None:
        raise HTTPException(404, "app not found")
    return a, pv


def rating_summaries(db, app_ids: list[int] | None = None) -> dict[int, dict]:
    """app_id -> RatingSummary, for every app with reviews (or only app_ids)."""
    q = select(m.Review.app_id, m.Review.rating, func.count()).group_by(m.Review.app_id, m.Review.rating)
    if app_ids is not None:
        q = q.where(m.Review.app_id.in_(app_ids))
    out: dict[int, dict] = {}
    for app_id, rating, n in db.execute(q):
        s = out.setdefault(app_id, {"histogram": {str(i): 0 for i in range(1, 6)}})
        if 1 <= rating <= 5:
            s["histogram"][str(rating)] += n
    for s in out.values():
        h = s["histogram"]
        s["count"] = sum(h.values())
        s["average"] = round(sum(int(k) * v for k, v in h.items()) / s["count"], 1) if s["count"] else None
    return out


def empty_summary() -> dict:
    return {"average": None, "count": 0, "histogram": {str(i): 0 for i in range(1, 6)}}


def _author(u: m.User | None) -> str:
    if u is None:
        return "Former user"
    return (u.name or "").strip() or (u.email or "").split("@")[0] or "A user"


def review_out(r: m.Review, author: m.User | None, me: m.User) -> dict:
    return {"id": r.id, "app_id": r.app_id, "rating": r.rating, "text": r.text, "version": r.version,
            "author": _author(author), "created_at": schemas.iso(r.created_at), "updated_at": schemas.iso(r.updated_at),
            "mine": r.user_id == me.id}


def report_out(r: m.IssueReport, app: m.App | None, user: m.User | None = None, admin: bool = False) -> dict:
    out = {"id": r.id, "app_id": r.app_id, "app_name": app.name if app else None, "version": r.version,
           "kind": r.kind, "text": r.text, "status": r.status, "admin_note": r.admin_note,
           "created_at": schemas.iso(r.created_at), "resolved_at": schemas.iso(r.resolved_at)}
    if admin:
        out["user_email"] = user.email if user else None
    return out


# ------------------------------------------------------------------ reviews

@router.get("/apps/{app_id}/reviews")
def list_reviews(app_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    _published(db, app_id)
    rows = db.execute(select(m.Review, m.User).outerjoin(m.User, m.User.id == m.Review.user_id)
                      .where(m.Review.app_id == app_id).order_by(m.Review.updated_at.desc(), m.Review.id.desc())
                      .limit(200)).all()
    reviews = [review_out(r, u, user) for r, u in rows]
    mine = next((x for x in reviews if x["mine"]), None)
    if mine is None:
        own = db.scalar(select(m.Review).where(m.Review.app_id == app_id, m.Review.user_id == user.id))
        mine = review_out(own, user, user) if own else None
    return {"summary": rating_summaries(db, [app_id]).get(app_id, empty_summary()), "mine": mine, "reviews": reviews}


@router.put("/apps/{app_id}/review")
def put_review(app_id: int, body: ReviewIn, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    _, pv = _published(db, app_id)
    if not 1 <= body.rating <= 5:
        raise HTTPException(400, "rating must be 1 to 5")
    text = (body.text or "").strip()
    if len(text) > 2000:
        raise HTTPException(400, "review text is at most 2000 characters")
    r = db.scalar(select(m.Review).where(m.Review.app_id == app_id, m.Review.user_id == user.id))
    if r is None:
        r = m.Review(app_id=app_id, user_id=user.id)
        db.add(r)
    r.rating, r.text, r.version, r.updated_at = body.rating, text or None, pv.version, m.utcnow()
    db.commit()
    return review_out(r, user, user)


@router.delete("/apps/{app_id}/review", status_code=204)
def delete_review(app_id: int, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    r = db.scalar(select(m.Review).where(m.Review.app_id == app_id, m.Review.user_id == user.id))
    if r is None:
        raise HTTPException(404, "no review")
    db.delete(r)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ issue reports

@router.post("/apps/{app_id}/reports", status_code=201)
def create_report(app_id: int, body: ReportIn, user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    app, pv = _published(db, app_id)
    if body.kind not in REPORT_KINDS:
        raise HTTPException(400, "kind must be one of " + ", ".join(REPORT_KINDS))
    text = body.text.strip()
    if not 10 <= len(text) <= 2000:
        raise HTTPException(400, "describe the problem in 10 to 2000 characters")
    open_n = db.scalar(select(func.count()).select_from(m.IssueReport)
                       .where(m.IssueReport.user_id == user.id, m.IssueReport.status == "open"))
    if open_n >= MAX_OPEN_REPORTS:
        raise HTTPException(409, f"you already have {MAX_OPEN_REPORTS} open reports; wait for an admin to look at them")
    r = m.IssueReport(app_id=app_id, user_id=user.id, version=pv.version, kind=body.kind, text=text)
    db.add(r)
    db.commit()
    audit.record(db, user.id, "report.create", str(r.id), f"{app.bundle_id} {body.kind}")
    notify.send("Issue reported", f"{app.name or app.bundle_id} {pv.version}: {body.kind.replace('-', ' ')} "
                                  f"(report #{r.id}, see Admin → Reports)")
    return report_out(r, app)


@router.get("/reports/mine")
def my_reports(user: m.User = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(m.IssueReport, m.App).outerjoin(m.App, m.App.id == m.IssueReport.app_id)
                      .where(m.IssueReport.user_id == user.id).order_by(m.IssueReport.id.desc())).all()
    return [report_out(r, a) for r, a in rows]


# ------------------------------------------------------------------ admin

@admin_router.get("/reports")
def admin_reports(status: str | None = None, db: Session = Depends(get_db)):
    q = (select(m.IssueReport, m.App, m.User).outerjoin(m.App, m.App.id == m.IssueReport.app_id)
         .outerjoin(m.User, m.User.id == m.IssueReport.user_id).order_by(m.IssueReport.id.desc()))
    if status:
        if status not in ("open", "resolved"):
            raise HTTPException(400, "status must be open or resolved")
        q = q.where(m.IssueReport.status == status)
    return [report_out(r, a, u, admin=True) for r, a, u in db.execute(q).all()]


def _report(db, report_id: int) -> m.IssueReport:
    r = db.get(m.IssueReport, report_id)
    if r is None:
        raise HTTPException(404, "report not found")
    return r


@admin_router.post("/reports/{report_id}/resolve")
def resolve_report(report_id: int, body: ResolveIn, admin: m.User = Depends(require_user),
                   db: Session = Depends(get_db)):
    r = _report(db, report_id)
    note = (body.note or "").strip()
    if len(note) > 1000:
        raise HTTPException(400, "note is at most 1000 characters")
    r.status, r.admin_note, r.resolved_at = "resolved", note or None, m.utcnow()
    db.commit()
    audit.record(db, admin.id, "report.resolve", str(r.id), None)
    return report_out(r, db.get(m.App, r.app_id), db.get(m.User, r.user_id), admin=True)


@admin_router.post("/reports/{report_id}/reopen")
def reopen_report(report_id: int, admin: m.User = Depends(require_user), db: Session = Depends(get_db)):
    r = _report(db, report_id)
    r.status, r.resolved_at = "open", None
    db.commit()
    audit.record(db, admin.id, "report.reopen", str(r.id), None)
    return report_out(r, db.get(m.App, r.app_id), db.get(m.User, r.user_id), admin=True)


@admin_router.delete("/reviews/{review_id}", status_code=204)
def admin_delete_review(review_id: int, admin: m.User = Depends(require_user), db: Session = Depends(get_db)):
    r = db.get(m.Review, review_id)
    if r is None:
        raise HTTPException(404, "review not found")
    detail = f"app {r.app_id}, user {r.user_id}, rating {r.rating}"
    db.delete(r)
    db.commit()
    audit.record(db, admin.id, "review.delete", str(review_id), detail)
    return Response(status_code=204)
