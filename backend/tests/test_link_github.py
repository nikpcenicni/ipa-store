"""Linking a GitHub repository to an existing (manually uploaded) app: SourceIn.app_id."""
import pytest

from app import db as dbm, models as m
from app.services import jobs, notify
from conftest import H, make_ipa
from test_admin_redesign import add_gh, gh  # noqa: F401  (gh is a fixture)


def upload(c, ipa):
    r = c.post("/api/admin/apps/upload", files={"file": ("a.ipa", ipa)}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()


def sign(c, vid):
    r = c.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert r.status_code == 202 and jobs.wait_all(20)
    return c.get(f"/api/admin/jobs/{r.json()['job_id']}").json()


def app_of(c, app_id):
    return [a for a in c.get("/api/admin/apps").json() if a["id"] == app_id][0]


@pytest.fixture
def notes(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda title, msg: sent.append((title, msg)) or True)
    return sent


def test_link_happy_path(admin_client, gh):
    manual = upload(admin_client, make_ipa("com.example.ghapp", "1.0", "1", "Mine"))
    r = add_gh(admin_client, app_id=manual["app_id"])
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["app_id"] == manual["app_id"] and s["kind"] == "github"
    assert admin_client.post(f"/api/admin/sources/{s['id']}/sync", headers=H).json()["new_versions"] == 2
    apps = admin_client.get("/api/admin/apps").json()
    assert len(apps) == 1 and apps[0]["bundle_id"] == "com.example.ghapp"  # no placeholder app
    assert [v["version"] for v in apps[0]["versions"]] == ["1.10.0", "1.9.0", "1.0"]
    assert apps[0]["source_ids"] == [s["id"]]  # no longer under the uploads
    assert [v["uploaded"] for v in apps[0]["versions"]] == [False, False, True]
    newest = apps[0]["versions"][0]
    job = sign(admin_client, newest["id"])
    assert job["status"] == "succeeded", job
    app = app_of(admin_client, manual["app_id"])
    assert app["bundle_id"] == "com.example.ghapp" and app["name"] == "Mine"
    assert app["versions"][0]["build_version"] == "110" and app["versions"][0]["status"] == "signed"
    assert admin_client.get("/api/admin/sources").json()[0]["app_id"] == manual["app_id"]


def test_link_errors(admin_client, gh):
    manual = upload(admin_client, make_ipa("com.example.ghapp", "1.0", "1"))
    aid = manual["app_id"]
    # only for GitHub sources
    r = admin_client.post("/api/admin/sources", json={"kind": "altstore", "url": "https://example.com/s.json",
                                                      "app_id": aid}, headers=H)
    assert r.status_code == 400 and "GitHub" in r.json()["detail"]
    # unknown app
    assert add_gh(admin_client, app_id=999999).status_code == 404
    # CSRF and non-admins
    assert admin_client.post("/api/admin/sources", json={"kind": "github", "url": "o/r", "app_id": aid}).status_code == 403
    # a placeholder app cannot be linked
    plain = add_gh(admin_client, "o/r").json()
    admin_client.post(f"/api/admin/sources/{plain['id']}/sync", headers=H)
    placeholder = admin_client.get("/api/admin/sources").json()[0]["app_id"]
    r = add_gh(admin_client, "o/other", app_id=placeholder)
    assert r.status_code == 400 and "placeholder" in r.json()["detail"]
    # one GitHub source per app
    assert add_gh(admin_client, "o/r2", app_id=aid).status_code == 201
    r = add_gh(admin_client, "o/r3", app_id=aid)
    assert r.status_code == 409 and "o/r2" in r.json()["detail"]
    # an app fed by an AltStore source
    db = dbm.SessionLocal()
    try:
        alt = m.Source(name="Alt", url="https://example.com/alt.json")
        other = m.App(bundle_id="com.example.alt", name="Alt app")
        db.add_all([alt, other])
        db.flush()
        db.add(m.AppVersion(app_id=other.id, version="1", source_id=alt.id, download_url="https://example.com/a.ipa"))
        db.commit()
        other_id = other.id
    finally:
        db.close()
    r = add_gh(admin_client, "o/r4", app_id=other_id)
    assert r.status_code == 409 and "AltStore" in r.json()["detail"]
    # nothing was created by the refused requests
    assert sorted(s["url"] for s in admin_client.get("/api/admin/sources").json()) == [
        "https://example.com/alt.json", "https://github.com/o/r", "https://github.com/o/r2"]


def test_link_requires_admin(user_client):
    r = user_client.post("/api/admin/sources", json={"kind": "github", "url": "o/r", "app_id": 1}, headers=H)
    assert r.status_code == 403


def test_bundle_id_mismatch_leaves_app_untouched(admin_client, gh, notes):
    manual = upload(admin_client, make_ipa("com.example.ghapp", "1.0", "1", "Mine"))
    sign(admin_client, manual["id"])
    admin_client.post(f"/api/admin/versions/{manual['id']}/publish", headers=H)
    gh.ipa = make_ipa("com.other.app", "1.10.0", "110", "Other")
    sid = add_gh(admin_client, app_id=manual["app_id"]).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = app_of(admin_client, manual["app_id"])["versions"][0]["id"]
    notes.clear()
    for _ in range(2):  # the retry uses the IPA already on disk and is refused again
        job = sign(admin_client, vid)
        assert job["status"] == "failed"
        assert "release asset is com.other.app, linked app is com.example.ghapp" in job["error"]
    assert notes and "com.other.app" in notes[-1][1]
    app = app_of(admin_client, manual["app_id"])
    assert app["bundle_id"] == "com.example.ghapp" and app["name"] == "Mine"
    by_id = {v["id"]: v for v in app["versions"]}
    assert by_id[vid]["status"] == "failed" and by_id[vid]["version"] == "1.10.0" and by_id[vid]["build_version"] is None
    assert "linked app is com.example.ghapp" in by_id[vid]["error"]
    assert by_id[manual["id"]]["status"] == "published" and by_id[manual["id"]]["version"] == "1.0"
    assert not any(a["bundle_id"] == "com.other.app" for a in admin_client.get("/api/admin/apps").json())


def test_unlink_keeps_app_and_versions(admin_client, gh):
    manual = upload(admin_client, make_ipa("com.example.ghapp", "1.0", "1"))
    sid = add_gh(admin_client, app_id=manual["app_id"]).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    newest = app_of(admin_client, manual["app_id"])["versions"][0]
    assert sign(admin_client, newest["id"])["status"] == "succeeded"
    assert admin_client.delete(f"/api/admin/sources/{sid}", headers=H).status_code == 204
    app = app_of(admin_client, manual["app_id"])
    assert sorted(v["version"] for v in app["versions"]) == ["1.0", "1.10.0", "1.9.0"]
    assert app["source_ids"] == [None] and all(v["source_id"] is None for v in app["versions"])
    assert [v["status"] for v in app["versions"] if v["id"] == newest["id"]] == ["signed"]
    # linking the repository again does not re-add releases the app already has
    sid2 = add_gh(admin_client, app_id=manual["app_id"]).json()["id"]
    assert admin_client.post(f"/api/admin/sources/{sid2}/sync", headers=H).json()["new_versions"] == 0


@pytest.mark.parametrize("same_bytes", [True, False])
def test_release_that_was_uploaded_takes_the_upload_over(admin_client, gh, same_bytes):
    ipa = gh.ipa if same_bytes else make_ipa("com.example.ghapp", "1.10.0", "110", "Rebuilt")  # same sha / same numbers
    manual = upload(admin_client, ipa)
    sid = add_gh(admin_client, app_id=manual["app_id"]).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    app = app_of(admin_client, manual["app_id"])
    gh_v = [v for v in app["versions"] if v["source_id"] == sid and v["version"] == "1.10.0"][0]
    assert app["versions"][0]["id"] == gh_v["id"]  # not downloaded yet, so taken for the newer one
    job = sign(admin_client, gh_v["id"])
    assert job["status"] == "succeeded" and job["target_version_id"] == manual["id"]
    app = app_of(admin_client, manual["app_id"])
    by_id = {v["id"]: v for v in app["versions"]}
    assert gh_v["id"] not in by_id and app["source_ids"] == [sid]
    now = by_id[manual["id"]]
    assert (now["status"], now["source_id"], now["uploaded"], now["sha256"]) == ("signed", sid, True, manual["sha256"])
    # a later sync does not add the release again
    gh.etag = '"gh9"'
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["new_versions"] == 0
    assert len(app_of(admin_client, manual["app_id"])["versions"]) == 2


def test_taking_over_a_live_upload_changes_nothing_for_users(admin_client, gh):
    """Unlinked: the source's own placeholder app turns out to be the uploaded one."""
    manual = upload(admin_client, gh.ipa)
    sign(admin_client, manual["id"])
    admin_client.post(f"/api/admin/versions/{manual['id']}/publish", headers=H)
    signed_at = app_of(admin_client, manual["app_id"])["versions"][0]["signed_at"]
    sid = add_gh(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    placeholder = next(a for a in admin_client.get("/api/admin/apps").json() if a["id"] != manual["app_id"])
    job = sign(admin_client, placeholder["versions"][0]["id"])
    assert job["status"] == "succeeded" and "now belongs to the source" in job["log"]
    app, = admin_client.get("/api/admin/apps").json()
    live = next(v for v in app["versions"] if v["status"] == "published")
    assert (live["id"], live["signed_at"], live["source_id"], live["uploaded"]) == (manual["id"], signed_at, sid, True)
    assert app["source_ids"] == [sid]


def test_failed_duplicates_from_before_are_settled(admin_client, gh):
    from app import db as dbm, models as m
    manual = upload(admin_client, gh.ipa)
    sid = add_gh(admin_client, app_id=manual["app_id"]).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = app_of(admin_client, manual["app_id"])["versions"][0]["id"]
    db = dbm.SessionLocal()
    v = db.get(m.AppVersion, vid)
    v.status, v.error, v.sha256 = "failed", "same IPA as version 1.10.0 (110), not signed again", manual["sha256"]
    db.commit()
    db.close()
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    versions = {v["id"]: v for v in app_of(admin_client, manual["app_id"])["versions"]}
    assert vid not in versions and versions[manual["id"]]["source_id"] == sid


def test_final_release_after_its_candidates_is_the_newest(admin_client, gh):
    """Candidates and the final release all say 1.10.0 inside and differ in the build number only."""
    manual = upload(admin_client, make_ipa("com.example.ghapp", "1.10.0", "105", "Candidate"))
    sign(admin_client, manual["id"])
    admin_client.post(f"/api/admin/versions/{manual['id']}/publish", headers=H)
    r = admin_client.post("/api/admin/sources", json={"kind": "github", "url": "o/r", "app_id": manual["app_id"],
                                                      "auto_sign": True, "auto_publish": True}, headers=H)
    assert r.status_code == 201, r.text
    assert len(admin_client.post(f"/api/admin/sources/{r.json()['id']}/sync", headers=H).json()["auto_sign_jobs"]) == 1
    from app.services import jobs
    assert jobs.wait_all(20)
    versions = app_of(admin_client, manual["app_id"])["versions"]
    assert [(v["version"], v["build_version"], v["status"]) for v in versions[:2]] == [
        ("1.10.0", "110", "published"), ("1.10.0", "105", "superseded")]
