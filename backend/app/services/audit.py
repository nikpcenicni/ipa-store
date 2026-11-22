from .. import models as m


def record(db, actor, action: str, target: str | None = None, detail: str | None = None):
    db.add(m.AuditLog(actor_user_id=getattr(actor, "id", actor), action=action,
                      target=target, detail=detail))
    db.commit()
