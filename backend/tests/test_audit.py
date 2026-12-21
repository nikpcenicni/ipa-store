import csv
import io
from datetime import datetime
from conftest import H, login


def _seed(entries):
    """entries: (actor email or None, action, target, detail, created_at or None)."""
    from app.db import SessionLocal
    from app import models as m
    db = SessionLocal()
    try:
        ids = {}
        for email, action, target, detail, when in entries:
            uid = None
            if email:
                u = db.query(m.User).filter_by(email=email).first()
                if u is None:
                    u = m.User(sub=f"t:{email}", email=email, name=email.split("@")[0], is_admin=False)
                    db.add(u)
                    db.flush()
                uid = u.id
            row = m.AuditLog(actor_user_id=uid, action=action, target=target, detail=detail)
            if when:
                row.created_at = when
            db.add(row)
            db.flush()
            ids[(action, target)] = row.id
        db.commit()
        return ids
    finally:
        db.close()


def test_audit_requires_admin(client):
    assert client.get("/api/admin/audit").status_code == 401
    assert client.get("/api/admin/audit.csv").status_code == 401
    login(client)
    assert client.get("/api/admin/audit").status_code == 403
    assert client.get("/api/admin/audit.csv").status_code == 403


def test_audit_lists_newest_first_with_actor(admin_client):
    _seed([("alice@example.com", "device.approve", "UDID-1", None, None),
           (None, "resign_all", "7", None, None)])
    r = admin_client.get("/api/admin/audit")
    assert r.status_code == 200
    body = r.json()
    assert body["next_before"] is None
    first, second = body["items"][:2]
    assert first["action"] == "resign_all" and first["actor_email"] is None and first["actor_user_id"] is None
    assert second["action"] == "device.approve" and second["actor_email"] == "alice@example.com"
    assert second["actor_name"] == "alice" and second["created_at"].endswith("Z")
    assert set(first) == {"id", "created_at", "actor_user_id", "actor_email", "actor_name", "action", "target", "detail"}


def test_audit_records_real_actions(admin_client):
    admin_client.post("/api/admin/resign-all", headers=H)
    items = admin_client.get("/api/admin/audit", params={"action": "resign_all"}).json()["items"]
    assert len(items) == 1 and items[0]["actor_email"] == "admin@example.com"


def test_audit_filters(admin_client):
    _seed([("alice@example.com", "device.approve", "UDID-AAA", None, datetime(2026, 1, 10, 12)),
           ("bob@example.com", "device.reject", "UDID-BBB", "too many", datetime(2026, 2, 1, 0, 30)),
           ("bob@example.com", "source.add", "3", "https://example.com/src.json", datetime(2026, 3, 5)),
           ("carol@example.com", "devicex", "X", "100%_off", datetime(2026, 3, 6))])

    def actions(**params):
        r = admin_client.get("/api/admin/audit", params=params)
        assert r.status_code == 200, r.text
        return [e["action"] for e in r.json()["items"]]

    assert actions(action="device.") == ["device.reject", "device.approve"]
    assert actions(action="device") == ["devicex", "device.reject", "device.approve"]
    assert actions(action="device.approve") == ["device.approve"]
    assert actions(action="%") == [] and actions(action="_evice") == []  # literal, not a LIKE pattern
    assert actions(actor="BOB@") == ["source.add", "device.reject"]
    assert actions(q="udid-a") == ["device.approve"]
    assert actions(q="EXAMPLE.COM/src") == ["source.add"]
    assert actions(q="0%_") == ["devicex"] and actions(q="0%x") == []
    assert actions(since="2026-02-01", until="2026-03-05") == ["source.add", "device.reject"]
    assert actions(until="2026-02-01T00:00:00Z") == ["device.approve"]
    assert actions(since="2026-02-01T01:00:00+01:00", until="2026-02-01") == ["device.reject"]
    assert actions(action="device.", actor="alice") == ["device.approve"]
    for bad in ({"since": "yesterday"}, {"until": "2026-13-01"}):
        r = admin_client.get("/api/admin/audit", params=bad)
        assert r.status_code == 400 and "invalid date" in r.json()["detail"]
        assert admin_client.get("/api/admin/audit.csv", params=bad).status_code == 400


def test_audit_cursor_pagination(admin_client):
    ids = _seed([("alice@example.com", "device.approve", f"U{i}", None, None) for i in range(7)])
    want = sorted(ids.values(), reverse=True)
    got, before = [], None
    while True:
        params = {"action": "device.approve", "limit": 3}
        if before is not None:
            params["before"] = before
        body = admin_client.get("/api/admin/audit", params=params).json()
        got += [e["id"] for e in body["items"]]
        before = body["next_before"]
        if before is None:
            break
    assert got == want
    assert len(admin_client.get("/api/admin/audit", params={"limit": 9999}).json()["items"]) <= 200
    assert len(admin_client.get("/api/admin/audit", params={"limit": 0}).json()["items"]) == 1


def test_audit_csv_export_is_injection_safe(admin_client, monkeypatch):
    from app.routes import admin_audit
    monkeypatch.setattr(admin_audit, "CSV_BATCH", 2)  # exercise the batching
    _seed([("=evil@example.com", "device.rename", "=HYPERLINK(\"http://x\")", "'a' -> '+1'", None),
           ("alice@example.com", "device.approve", "-2+3", "@SUM(A1)", None),
           ("alice@example.com", "device.reject", "\tTAB", "\rCR", None),
           ("alice@example.com", "device.disable", "plain, \"quoted\"", "line\nbreak", None),
           ("alice@example.com", "source.add", "1", "x", None)])
    r = admin_client.get("/api/admin/audit.csv", params={"action": "device."})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="audit-log.csv"'
    assert r.headers["cache-control"] == "no-store"
    assert r.text.startswith('"id","created_at","actor_email","actor_user_id","action","target","detail"\r\n')
    rows = list(csv.reader(io.StringIO(r.text, newline="")))
    assert rows[0] == ["id", "created_at", "actor_email", "actor_user_id", "action", "target", "detail"]
    body = rows[1:]
    assert [x[4] for x in body] == ["device.disable", "device.reject", "device.approve", "device.rename"]
    disable, reject, approve, rename = body
    assert disable[5:] == ['plain, "quoted"', "line\nbreak"]
    assert reject[5:] == ["'\tTAB", "'\rCR"]
    assert approve[5:] == ["'-2+3", "'@SUM(A1)"]
    assert rename[2] == "'=evil@example.com" and rename[5] == "'=HYPERLINK(\"http://x\")" and rename[6] == "'a' -> '+1'"
    for row in body:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@", "\t", "\r"))


def test_audit_source_url_is_stripped(admin_client):
    from app.services import audit
    assert audit.safe_url("https://user:pw@example.com:8443/a/src.json?token=abc#x") == "https://example.com:8443/a/src.json"
    assert audit.safe_url("https://example.com/src.json") == "https://example.com/src.json"


def test_audit_never_contains_the_p12_password(admin_client, env):
    login(admin_client, "admin@example.com", True)
    admin_client.post("/api/admin/resign-all", headers=H)
    r = admin_client.get("/api/admin/audit.csv")
    assert "hunter2-secret" not in r.text
