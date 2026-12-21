"""Reviews and issue reports."""
from app import db as dbm, models as m
from app.services import notify
from conftest import H, login
from test_app import seed_published


def _app(client, email="u@example.com", name=None):
    app_id, _ = seed_published()
    login(client, email)
    return app_id


def test_review_upsert_summary_and_privacy(client):
    app_id = _app(client)
    r = client.put(f"/api/apps/{app_id}/review", json={"rating": 4, "text": "  Works great  "}, headers=H)
    assert r.status_code == 200 and r.json()["text"] == "Works great" and r.json()["version"] == "1.0"
    assert r.json()["author"] == "u" and "@" not in r.json()["author"]
    client.put(f"/api/apps/{app_id}/review", json={"rating": 2}, headers=H)  # replaces, not a second review
    login(client, "other@example.com")
    client.put(f"/api/apps/{app_id}/review", json={"rating": 5, "text": "<b>hi</b>"}, headers=H)
    body = client.get(f"/api/apps/{app_id}/reviews").json()
    assert body["summary"] == {"average": 3.5, "count": 2, "histogram": {"1": 0, "2": 1, "3": 0, "4": 0, "5": 1}}
    assert body["mine"]["rating"] == 5 and body["mine"]["text"] == "<b>hi</b>"  # stored as text; the UI never renders HTML
    assert [x["mine"] for x in body["reviews"]] == [True, False]
    assert "user_id" not in body["reviews"][0] and "email" not in str(body["reviews"])
    assert client.get("/api/apps").json()[0]["rating"]["count"] == 2
    assert client.get(f"/api/apps/{app_id}").json()["rating"]["average"] == 3.5


def test_review_validation_and_delete(client):
    app_id = _app(client)
    assert client.put(f"/api/apps/{app_id}/review", json={"rating": 0}, headers=H).status_code == 400
    assert client.put(f"/api/apps/{app_id}/review", json={"rating": 6}, headers=H).status_code == 400
    assert client.put(f"/api/apps/{app_id}/review", json={"rating": 3, "text": "x" * 2001}, headers=H).status_code == 400
    assert client.put(f"/api/apps/999/review", json={"rating": 3}, headers=H).status_code == 404
    assert client.put(f"/api/apps/{app_id}/review", json={"rating": 3}).status_code == 403  # CSRF header
    assert client.delete(f"/api/apps/{app_id}/review", headers=H).status_code == 404
    client.put(f"/api/apps/{app_id}/review", json={"rating": 3}, headers=H)
    assert client.delete(f"/api/apps/{app_id}/review", headers=H).status_code == 204
    assert client.get(f"/api/apps/{app_id}/reviews").json()["summary"]["count"] == 0


def test_reviews_need_login(client):
    app_id, _ = seed_published()
    assert client.get(f"/api/apps/{app_id}/reviews").status_code == 401


def test_admin_deletes_review_and_it_is_audited(client):
    app_id = _app(client)
    rid = client.put(f"/api/apps/{app_id}/review", json={"rating": 1, "text": "spam"}, headers=H).json()["id"]
    assert client.delete(f"/api/admin/reviews/{rid}", headers=H).status_code == 403
    login(client, "admin@example.com", True)
    assert client.delete(f"/api/admin/reviews/{rid}", headers=H).status_code == 204
    assert client.delete(f"/api/admin/reviews/{rid}", headers=H).status_code == 404
    db = dbm.SessionLocal()
    assert db.query(m.AuditLog).filter_by(action="review.delete", target=str(rid)).count() == 1
    db.close()


def test_report_flow(client, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda t, msg: sent.append((t, msg)) or True)
    app_id = _app(client)
    assert client.post(f"/api/apps/{app_id}/reports", json={"kind": "crashes", "text": "short"}, headers=H).status_code == 400
    assert client.post(f"/api/apps/{app_id}/reports", json={"kind": "bogus", "text": "long enough text"}, headers=H).status_code == 400
    r = client.post(f"/api/apps/{app_id}/reports", json={"kind": "crashes", "text": "Crashes on launch every time"}, headers=H)
    assert r.status_code == 201 and r.json()["status"] == "open" and r.json()["version"] == "1.0" and "user_email" not in r.json()
    rid = r.json()["id"]
    assert sent and sent[0][0] == "Issue reported" and "Crashes on launch" not in sent[0][1]  # no user text in notifications
    assert client.get("/api/reports/mine").json()[0]["id"] == rid
    assert client.get("/api/admin/reports").status_code == 403

    login(client, "admin@example.com", True)
    lst = client.get("/api/admin/reports?status=open").json()
    assert lst[0]["id"] == rid and lst[0]["user_email"] == "u@example.com" and lst[0]["app_name"] == "Demo"
    assert client.get("/api/admin/reports?status=bogus").status_code == 400
    r = client.post(f"/api/admin/reports/{rid}/resolve", json={"note": "Fixed in 1.1"}, headers=H).json()
    assert r["status"] == "resolved" and r["admin_note"] == "Fixed in 1.1" and r["resolved_at"]
    assert client.get("/api/admin/reports?status=open").json() == []
    assert client.post(f"/api/admin/reports/{rid}/reopen", headers=H).json()["status"] == "open"
    assert client.post("/api/admin/reports/999/resolve", json={}, headers=H).status_code == 404

    login(client, "u@example.com")
    mine = client.get("/api/reports/mine").json()[0]
    assert mine["status"] == "open" and mine["admin_note"] == "Fixed in 1.1"


def test_open_report_limit(client):
    app_id = _app(client)
    for i in range(10):
        assert client.post(f"/api/apps/{app_id}/reports", json={"kind": "other", "text": f"problem number {i}"}, headers=H).status_code == 201
    assert client.post(f"/api/apps/{app_id}/reports", json={"kind": "other", "text": "one too many"}, headers=H).status_code == 409
