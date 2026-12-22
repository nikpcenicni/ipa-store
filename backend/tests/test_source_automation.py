"""Background source sync (SOURCE_SYNC_HOURS) and per-source auto_sign / auto_publish."""
import threading
import time

import httpx
import pytest
from sqlalchemy import select

from app import db as dbm, models as m
from app.services import autosync, jobs, notify, source_sync
from conftest import H, login, make_ipa

SRC = "https://example.com/source.json"


def doc(*versions, bundle="com.example.app"):
    return {"name": "Src", "apps": [{
        "bundleIdentifier": bundle, "name": "Demo", "developerName": "Dev",
        "versions": [{"version": v, "buildVersion": v, "downloadURL": f"https://cdn.example.com/{v}.ipa", "size": 10}
                     for v in versions]}]}


class Remote:
    def __init__(self):
        self.doc = doc("1.0")
        self.n = 0
        self.fail = False

    def handler(self, request: httpx.Request):
        if request.url.path == "/source.json":
            if self.fail:
                return httpx.Response(500)
            self.n += 1
            return httpx.Response(200, json=self.doc, headers={"ETag": f'"{self.n}"'})
        if request.url.path.endswith(".ipa"):
            v = request.url.path.rsplit("/", 1)[-1][:-4]
            return httpx.Response(200, content=make_ipa(version=v, build=v))
        return httpx.Response(404)


@pytest.fixture
def remote(monkeypatch):
    r = Remote()
    monkeypatch.setattr(source_sync, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(r.handler)))
    return r


@pytest.fixture
def notes(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda title, msg: sent.append((title, msg)) or True)
    return sent


def add(c, **kw):
    return c.post("/api/admin/sources", json={"name": "Src", "url": SRC, **kw}, headers=H)


def sync(c, sid):
    r = c.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.status_code == 200, r.text
    assert jobs.wait_all(20)
    return r.json()


def versions(c):
    return {v["version"]: v["status"] for v in c.get("/api/admin/versions").json()}


# ---------------------------------------------------------------- flags

def test_source_flags_create_and_patch(admin_client):
    assert add(admin_client, auto_publish=True).status_code == 400
    s = add(admin_client).json()
    assert (s["auto_sign"], s["auto_publish"], s["last_auto_sync_at"]) == (False, False, None)
    sid = s["id"]
    url = f"/api/admin/sources/{sid}"
    assert admin_client.patch(url, json={"auto_publish": True}, headers=H).status_code == 400
    r = admin_client.patch(url, json={"auto_sign": True, "auto_publish": True}, headers=H)
    assert r.status_code == 200 and (r.json()["auto_sign"], r.json()["auto_publish"]) == (True, True)
    r = admin_client.patch(url, json={"name": "  Renamed  "}, headers=H)
    assert r.json()["name"] == "Renamed" and r.json()["auto_publish"] is True
    assert admin_client.patch(url, json={"name": " "}, headers=H).json()["name"] == "Renamed"
    # turning auto_sign off turns auto_publish off too
    r = admin_client.patch(url, json={"auto_sign": False}, headers=H)
    assert (r.json()["auto_sign"], r.json()["auto_publish"]) == (False, False)
    assert admin_client.patch(url, json={"auto_sign": False, "auto_publish": True}, headers=H).status_code == 400
    assert admin_client.patch("/api/admin/sources/9999", json={}, headers=H).status_code == 404
    assert admin_client.patch(url, json={"auto_sign": True}).status_code == 403  # CSRF header missing
    s = add(admin_client, url="https://example.com/b.json", auto_sign=True, auto_publish=True).json()
    assert (s["auto_sign"], s["auto_publish"]) == (True, True)


def test_patch_source_requires_admin(client):
    assert client.patch("/api/admin/sources/1", json={}, headers=H).status_code == 401
    login(client)
    assert client.patch("/api/admin/sources/1", json={}, headers=H).status_code == 403


# ---------------------------------------------------------------- auto sign / publish

def test_no_automation_by_default(admin_client, remote, notes):
    sid = add(admin_client).json()["id"]
    assert sync(admin_client, sid)["auto_sign_jobs"] == []
    assert versions(admin_client) == {"1.0": "new"}


def test_auto_sign_only_signs(admin_client, remote, notes):
    sid = add(admin_client, auto_sign=True).json()["id"]
    r = sync(admin_client, sid)
    assert len(r["auto_sign_jobs"]) == 1
    job = admin_client.get(f"/api/admin/jobs/{r['auto_sign_jobs'][0]}").json()
    assert job["status"] == "succeeded" and job["auto"] == "sign" and job["kind"] == "sign"
    assert versions(admin_client) == {"1.0": "signed"}
    titles = [t for t, _ in notes]
    assert "New versions queued automatically" in titles and "New version signed automatically" in titles


def test_auto_publish_publishes_and_supersedes(admin_client, remote, notes):
    sid = add(admin_client, auto_sign=True, auto_publish=True).json()["id"]
    sync(admin_client, sid)
    assert versions(admin_client) == {"1.0": "published"}
    # an App Store conflict does not block publishing, manual or automatic
    app_id = admin_client.get("/api/admin/apps").json()[0]["id"]
    admin_client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "YouTube"}, headers=H)
    remote.doc = doc("1.0", "1.1")
    sync(admin_client, sid)
    assert versions(admin_client) == {"1.0": "superseded", "1.1": "published"}
    assert "New version published automatically" in [t for t, _ in notes]
    db = dbm.SessionLocal()
    try:
        acts = [a.action for a in db.scalars(select(m.AuditLog).where(m.AuditLog.actor_user_id.is_(None)))]
    finally:
        db.close()
    assert acts.count("version.auto_publish") == 2 and acts.count("version.publish") == 2


def test_only_the_newest_new_version_is_signed(admin_client, remote, notes):
    remote.doc = doc("1.0", "1.2", "1.10")
    sid = add(admin_client, auto_sign=True).json()["id"]
    assert len(sync(admin_client, sid)["auto_sign_jobs"]) == 1
    assert versions(admin_client) == {"1.0": "new", "1.2": "new", "1.10": "signed"}
    # an older version appearing later is not newest: nothing queued
    remote.doc = doc("1.0", "1.2", "1.10", "1.5")
    assert sync(admin_client, sid)["auto_sign_jobs"] == []
    assert versions(admin_client)["1.5"] == "new"


def test_auto_publish_skipped_when_newer_is_live(admin_client, remote, notes):
    sid = add(admin_client).json()["id"]
    remote.doc = doc("1.0", "2.0")
    sync(admin_client, sid)
    db = dbm.SessionLocal()
    try:
        v1 = db.scalar(select(m.AppVersion).where(m.AppVersion.version == "1.0"))
        v2 = db.scalar(select(m.AppVersion).where(m.AppVersion.version == "2.0"))
        v2.status = "published"
        job = m.SignJob(kind="sign", target_version_id=v1.id, auto="publish")
        db.add(job)
        db.commit()
        jid = job.id
    finally:
        db.close()
    jobs.start(jid)
    assert jobs.wait_all(20)
    assert versions(admin_client) == {"1.0": "signed", "2.0": "published"}
    assert "already published and newer" in admin_client.get(f"/api/admin/jobs/{jid}").json()["log"]
    assert "Automatic publish skipped" in [t for t, _ in notes]


def test_failed_auto_sign_is_notified(admin_client, remote, notes, monkeypatch):
    sid = add(admin_client, auto_sign=True, auto_publish=True).json()["id"]
    monkeypatch.setenv("ZSIGN_BIN", "/nonexistent/zsign")
    r = sync(admin_client, sid)
    assert admin_client.get(f"/api/admin/jobs/{r['auto_sign_jobs'][0]}").json()["status"] == "failed"
    assert versions(admin_client) == {"1.0": "failed"}
    assert any(t == "Sign job failed" and "automatically" in msg for t, msg in notes)


# ---------------------------------------------------------------- scheduler

def test_run_round_syncs_every_source_and_records_it(admin_client, remote, notes):
    a = add(admin_client, auto_sign=True).json()["id"]
    b = add(admin_client, url="https://example.com/other.json").json()["id"]  # 404: an error, not a crash
    assert autosync.run_round() == {"synced": 1, "failed": 1}
    assert jobs.wait_all(20)
    by_id = {s["id"]: s for s in admin_client.get("/api/admin/sources").json()}
    assert by_id[a]["last_auto_sync_at"] and by_id[a]["last_status"].startswith("ok")
    assert by_id[b]["last_auto_sync_at"] and by_id[b]["last_status"].startswith("error")
    assert versions(admin_client) == {"1.0": "signed"}


def test_run_round_skipped_while_a_job_is_queued(admin_client, remote):
    add(admin_client)
    db = dbm.SessionLocal()
    try:
        db.add(m.SignJob(kind="resign_all", status="queued"))
        db.commit()
    finally:
        db.close()
    assert autosync.run_round() is None
    assert remote.n == 0
    assert admin_client.get("/api/admin/sources").json()[0]["last_auto_sync_at"] is None


def test_scheduler_runs_with_the_app(admin_client):
    s = add(admin_client).json()
    assert s["next_auto_sync_at"] is not None
    assert autosync.start_scheduler() is False  # already running


def test_scheduler_off_with_zero(env, monkeypatch):
    monkeypatch.setenv("SOURCE_SYNC_HOURS", "0")
    assert autosync.start_scheduler() is False
    assert autosync.next_run_at() is None


def test_loop_survives_exceptions(env, monkeypatch):
    calls = []

    def boom(stop=None):
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(autosync, "run_round", boom)
    monkeypatch.setattr(autosync, "FIRST_DELAY", 0)
    stop = threading.Event()
    t = threading.Thread(target=autosync._loop, args=(stop, 3600), daemon=True)
    t.start()
    for _ in range(100):
        if calls:
            break
        time.sleep(0.02)
    assert calls and t.is_alive()  # waiting for the next round, not dead
    stop.set()
    t.join(2)
    assert not t.is_alive()


# ---------------- a source takes over an uploaded app ----------------

def uploaded(c, version="1.0", build="7"):
    v = c.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa(version=version, build=build))}, headers=H).json()
    c.post(f"/api/admin/versions/{v['id']}/sign", headers=H)
    assert jobs.wait_all(10)
    assert c.post(f"/api/admin/versions/{v['id']}/publish", headers=H).status_code == 200
    return v


def the_app(c):
    app, = c.get("/api/admin/apps").json()
    return app


def test_source_takes_over_the_same_version(admin_client, remote, notes):
    manual = uploaded(admin_client)
    assert the_app(admin_client)["source_ids"] == [None]
    remote.doc = doc("1.0")
    del remote.doc["apps"][0]["versions"][0]["buildVersion"]  # like many sources
    sid = add(admin_client).json()["id"]
    assert sync(admin_client, sid)["new_versions"] == 0
    app = the_app(admin_client)
    v, = app["versions"]
    assert app["source_ids"] == [sid]
    assert (v["id"], v["status"], v["source_id"], v["uploaded"]) == (manual["id"], "published", sid, True)
    assert v["download_url"]


def test_new_versions_of_an_uploaded_app_follow_the_sources_automation(admin_client, remote, notes):
    manual = uploaded(admin_client)
    remote.doc = doc("1.1")
    sid = add(admin_client, auto_sign=True, auto_publish=True).json()["id"]
    sync(admin_client, sid)
    assert jobs.wait_all(10)
    app = the_app(admin_client)
    assert app["source_ids"] == [sid]
    assert {v["version"]: (v["status"], v["uploaded"]) for v in app["versions"]} == {
        "1.1": ("published", False), "1.0": ("superseded", True)}
    assert manual["id"] in [v["id"] for v in app["versions"]]


def test_an_unchanged_source_still_claims_what_was_uploaded_since(admin_client, remote, notes):
    """For stores that had both before this existed."""
    remote.doc = doc("1.0")
    sid = add(admin_client).json()["id"]
    sync(admin_client, sid)
    db = dbm.SessionLocal()
    v = db.scalar(select(m.AppVersion))
    v.source_id, v.download_url = None, None  # as an upload looked before 0.5.0
    db.commit()
    db.close()
    assert the_app(admin_client)["source_ids"] == [None]
    assert sync(admin_client, sid)["not_modified"] is True
    app = the_app(admin_client)
    assert app["source_ids"] == [sid] and app["versions"][0]["uploaded"] is True


def test_deleting_the_source_brings_it_back_to_the_uploads(admin_client, remote, notes):
    uploaded(admin_client)
    remote.doc = doc("1.1")
    sid = add(admin_client).json()["id"]
    sync(admin_client, sid)
    assert admin_client.delete(f"/api/admin/sources/{sid}", headers=H).status_code == 204
    app = the_app(admin_client)
    assert app["source_ids"] == [None] and {v["version"]: v["uploaded"] for v in app["versions"]} == {"1.1": False, "1.0": True}
