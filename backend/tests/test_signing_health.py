"""Certificate/profile expiry (manual and from App Store Connect) and "profile changed" detection."""
import json
import os
import time
from datetime import datetime, timedelta

import pytest

from conftest import H, make_ipa
from test_asc import asc_env, device_id, register, wait  # noqa: F401  (fixture)


def upload_sign_publish(client, bundle="com.example.health") -> int:
    vid = client.post("/api/admin/apps/upload", headers=H,
                      files={"file": ("a.ipa", make_ipa(bundle_id=bundle))}).json()["id"]
    assert client.post(f"/api/admin/versions/{vid}/sign", headers=H).status_code == 202
    wait()
    assert client.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 200
    return vid


def status(client):
    r = client.get("/api/admin/signing/status")
    assert r.status_code == 200
    return r.json()


def put(client, body, headers=H):
    return client.put("/api/admin/signing/expiry", headers=headers, json=body)


# ------------------------------------------------------------------ API

def test_requires_admin_and_csrf(user_client):
    assert user_client.get("/api/admin/signing/status").status_code == 403
    assert put(user_client, {"profile_expires_at": "2030-01-01"}).status_code == 403


def test_csrf_required(admin_client):
    assert put(admin_client, {"profile_expires_at": "2030-01-01"}, headers={}).status_code == 403


def test_status_without_dates(admin_client):
    s = status(admin_client)
    assert s["warn_days"] == 30
    for k in ("certificate", "profile"):
        assert s[k] == {"expires_at": None, "source": None, "apple_expires_at": None, "manual_expires_at": None,
                        "days_left": None, "warning": False, "expired": False}
    assert s["profile_present"] is True and s["profile_changed"] is False and s["last_resign_at"] is None


def test_manual_dates_set_keep_and_clear(admin_client):
    soon = (datetime.utcnow() + timedelta(days=10, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = put(admin_client, {"certificate_expires_at": "2099-03-01", "profile_expires_at": soon})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["certificate"]["expires_at"] == "2099-03-01T00:00:00Z" and s["certificate"]["source"] == "manual"
    assert s["certificate"]["warning"] is False and s["certificate"]["days_left"] > 365
    assert s["profile"]["days_left"] == 10 and s["profile"]["warning"] and not s["profile"]["expired"]
    # only the keys sent change
    s = put(admin_client, {"profile_expires_at": "2020-01-01T12:00:00+02:00"}).json()
    assert s["certificate"]["manual_expires_at"] == "2099-03-01T00:00:00Z"
    assert s["profile"]["expires_at"] == "2020-01-01T10:00:00Z"
    assert s["profile"]["expired"] and s["profile"]["warning"] and s["profile"]["days_left"] < 0
    s = put(admin_client, {"profile_expires_at": None}).json()
    assert s["profile"]["expires_at"] is None and s["profile"]["source"] is None
    assert s["certificate"]["source"] == "manual"


@pytest.mark.parametrize("bad", ["", "tomorrow", "2027-13-01", "1999-01-01", 5])
def test_manual_date_invalid(admin_client, bad):
    r = put(admin_client, {"certificate_expires_at": bad})
    assert r.status_code in (400, 422)


def test_manual_date_is_audited(admin_client):
    put(admin_client, {"profile_expires_at": "2030-05-01"})
    from app.db import SessionLocal
    from app import models as m
    db = SessionLocal()
    try:
        row = db.query(m.AuditLog).filter_by(action="signing.expiry").one()
        assert "profile_expires_at=2030-05-01" in row.detail
    finally:
        db.close()


def test_warn_days_setting(admin_client, monkeypatch):
    monkeypatch.setenv("EXPIRY_WARN_DAYS", "5")
    day = (datetime.utcnow() + timedelta(days=10)).strftime("%Y-%m-%d")
    s = put(admin_client, {"profile_expires_at": day}).json()
    assert s["warn_days"] == 5 and s["profile"]["warning"] is False


# ------------------------------------------------------------------ profile changed

def test_profile_changed_after_replacing_profile_until_resign(admin_client, env):
    assert status(admin_client)["profile_changed"] is False
    upload_sign_publish(admin_client)
    assert status(admin_client)["profile_changed"] is False
    prov = env["tmp"] / "certs" / "adhoc.mobileprovision"
    prov.write_bytes(b"x" * 10)  # test placeholder: a different size, as a replaced profile would have
    assert status(admin_client)["profile_changed"] is True
    assert admin_client.post("/api/admin/resign-all", headers=H).status_code == 202
    wait()
    s = status(admin_client)
    assert s["profile_changed"] is False and s["last_resign_at"] is not None


def test_mtime_change_alone_counts(admin_client, env):
    upload_sign_publish(admin_client)
    prov = env["tmp"] / "certs" / "adhoc.mobileprovision"
    st = os.stat(prov)
    os.utime(prov, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert status(admin_client)["profile_changed"] is True


def test_unpublished_and_legacy_versions_do_not_count(admin_client, env):
    vid = upload_sign_publish(admin_client)
    from app.db import SessionLocal
    from app import models as m
    db = SessionLocal()
    try:  # a version signed before the stat was recorded
        v = db.get(m.AppVersion, vid)
        v.signed_profile_mtime_ns = v.signed_profile_size = None
        db.commit()
    finally:
        db.close()
    # signed but not published: does not count either
    other = admin_client.post("/api/admin/apps/upload", headers=H,
                              files={"file": ("b.ipa", make_ipa(bundle_id="com.example.other"))}).json()["id"]
    admin_client.post(f"/api/admin/versions/{other}/sign", headers=H)
    wait()
    (env["tmp"] / "certs" / "adhoc.mobileprovision").write_bytes(b"changed")
    assert status(admin_client)["profile_changed"] is False


def test_missing_profile_is_not_reported_as_changed(admin_client, env):
    upload_sign_publish(admin_client)
    os.unlink(env["tmp"] / "certs" / "adhoc.mobileprovision")
    s = status(admin_client)
    assert s["profile_present"] is False and s["profile_changed"] is False


def test_failed_resign_keeps_banner(admin_client, env, monkeypatch):
    upload_sign_publish(admin_client)
    (env["tmp"] / "certs" / "adhoc.mobileprovision").write_bytes(b"new profile")
    monkeypatch.setenv("ZSIGN_BIN", "/nonexistent/zsign")
    admin_client.post("/api/admin/resign-all", headers=H)
    wait()
    s = status(admin_client)
    assert s["profile_changed"] is True and s["last_resign_at"] is None


# ------------------------------------------------------------------ App Store Connect

def test_apple_dates_from_api(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2027-06-30T10:00:00.000+0000"}
    put(admin_client, {"certificate_expires_at": "2026-01-01", "profile_expires_at": "2026-01-01"})
    register(admin_client, "00008110-000A1B2C3D4E5F80")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F80')}/approve", headers=H)
    wait()
    assert ("GET", "/v1/certificates/C0") in fake.calls
    s = status(admin_client)
    assert s["certificate"]["source"] == "apple" and s["certificate"]["expires_at"] == "2027-06-30T10:00:00Z"
    assert s["certificate"]["manual_expires_at"] == "2026-01-01T00:00:00Z"  # kept, but Apple's date wins
    assert s["profile"]["source"] == "apple" and s["profile"]["expires_at"] == "2027-12-01T00:00:00Z"
    a = admin_client.get("/api/admin/apple/status").json()
    assert a["certificate"]["expires_at"] == "2027-06-30T10:00:00Z" and a["certificate"]["serial"] == "AA"
    # without the managed profile file the signer uses PROV_PATH, so Apple's profile date no longer applies
    os.unlink(asc_env["signing"] / "adhoc.mobileprovision")
    s = status(admin_client)
    assert s["profile"]["source"] == "manual" and s["certificate"]["source"] == "apple"


def test_certificate_lookup_failure_does_not_stop_sync(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    fake.fail = ("GET", "/v1/certificates/", "temporarily unavailable")
    register(admin_client, "00008110-000A1B2C3D4E5F81")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F81')}/approve", headers=H)
    wait()
    job = next(j for j in admin_client.get("/api/admin/jobs").json() if j["kind"] == "apple_sync")
    assert job["status"] == "succeeded" and "expiry date not updated" in job["log"]
    assert status(admin_client)["profile"]["source"] == "apple"


def test_apple_dates_ignored_when_automation_off(asc_env, admin_client, monkeypatch):
    asc_env["fake"].certs["C0"] = {"serialNumber": "AA", "expirationDate": "2027-06-30T10:00:00.000+0000"}
    register(admin_client, "00008110-000A1B2C3D4E5F82")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F82')}/approve", headers=H)
    wait()
    monkeypatch.setenv("ASC_ENABLED", "0")
    s = status(admin_client)
    assert s["certificate"]["source"] is None and s["profile"]["source"] is None


def test_status_never_leaks_signing_material(asc_env, admin_client):
    asc_env["fake"].certs["C0"] = {"serialNumber": "AA", "expirationDate": "2027-06-30T10:00:00.000+0000"}
    register(admin_client, "00008110-000A1B2C3D4E5F83")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F83')}/approve", headers=H)
    wait()
    blob = json.dumps(status(admin_client))
    assert "hunter2-secret" not in blob and "PRIVATE KEY" not in blob and "Fake" not in blob and "/" not in blob  # no paths either


# ------------------------------------------------------------------ notifications

@pytest.fixture
def sent(env, monkeypatch):
    from app.services import notify
    out = []
    monkeypatch.setattr(notify, "enabled", lambda: True)
    monkeypatch.setattr(notify, "send", lambda title, msg: out.append((title, msg)) or True)
    return out


def _db():
    from app.db import SessionLocal, init_db
    init_db()
    return SessionLocal()


def test_thresholds(env, monkeypatch):
    from app.services import signing_health as sh
    assert sh.thresholds() == [30, 7, 1, 0]
    monkeypatch.setenv("EXPIRY_WARN_DAYS", "5")
    assert sh.thresholds() == [5, 1, 0]
    monkeypatch.setenv("EXPIRY_WARN_DAYS", "1")
    assert sh.thresholds() == [1, 0]
    now = datetime(2027, 1, 1)
    assert sh.level(now + timedelta(days=6), now) is None
    monkeypatch.setenv("EXPIRY_WARN_DAYS", "30")
    assert sh.level(now + timedelta(days=40), now) is None
    assert sh.level(now + timedelta(days=30, hours=1), now) == 30
    assert sh.level(now + timedelta(days=7, hours=23), now) == 7
    assert sh.level(now + timedelta(hours=3), now) == 1
    assert sh.level(now - timedelta(seconds=1), now) == 0


def test_notifies_once_per_threshold_and_survives_restart(sent):
    from app.services import signing_health as sh
    now = datetime(2027, 1, 1)
    db = _db()
    try:
        sh.set_manual(db, {"profile_expires_at": "2027-01-21"})  # 20 days left
        assert sh.check(db, now) == ["profile"]
        assert "expires in 20 days" in sent[-1][0] and sh.DOCS_URL in sent[-1][1]
        assert sh.check(db, now + timedelta(days=5)) == []  # still the 30-day threshold
    finally:
        db.close()
    db = _db()  # a new session, as after a restart: what was sent comes from the database
    try:
        assert sh.check(db, now + timedelta(days=6)) == []
        assert sh.check(db, now + timedelta(days=14)) == ["profile"]  # 6 days left: 7-day threshold
        assert sh.check(db, now + timedelta(days=19, hours=1)) == ["profile"]  # 1-day threshold
        assert sh.check(db, now + timedelta(days=19, hours=2)) == []
        assert sh.check(db, now + timedelta(days=21)) == ["profile"] and "expired" in sent[-1][0]
        assert sh.check(db, now + timedelta(days=40)) == []
        assert len(sent) == 4
        # renewed: a new date starts again
        sh.set_manual(db, {"profile_expires_at": "2028-01-10"})
        assert sh.check(db, datetime(2027, 12, 20)) == ["profile"]
    finally:
        db.close()


def test_jumping_past_thresholds_sends_one_message(sent):
    from app.services import signing_health as sh
    db = _db()
    try:
        sh.set_manual(db, {"certificate_expires_at": "2027-01-03", "profile_expires_at": "2026-12-01"})
        assert sorted(sh.check(db, datetime(2027, 1, 1))) == ["certificate", "profile"]
        assert len(sent) == 2
        assert any(t.startswith("Distribution certificate expires in 2 days") for t, _ in sent)
        assert any(t == "Ad Hoc provisioning profile expired" for t, _ in sent)
    finally:
        db.close()


def test_push_certificate_only_with_app_sync(admin_client, monkeypatch):
    s = put(admin_client, {"push_certificate_expires_at": "2099-01-01"}).json()
    assert s["push_certificate"] is None
    monkeypatch.setenv("MDM_ENABLED", "1")
    s = status(admin_client)["push_certificate"]
    assert (s["expires_at"], s["source"], s["warning"]) == ("2099-01-01T00:00:00Z", "manual", False)
    s = put(admin_client, {"certificate_expires_at": "2099-02-01"}).json()
    assert s["push_certificate"]["manual_expires_at"] == "2099-01-01T00:00:00Z"
    assert put(admin_client, {"push_certificate_expires_at": None}).json()["push_certificate"]["expires_at"] is None


def test_push_certificate_notifications(sent, monkeypatch):
    from app.services import signing_health as sh
    db = _db()
    try:
        sh.set_manual(db, {"push_certificate_expires_at": "2027-01-21"})
        assert sh.check(db, datetime(2027, 1, 1)) == []  # app sync is off
        monkeypatch.setenv("MDM_ENABLED", "1")
        assert sh.check(db, datetime(2027, 1, 1)) == ["push_certificate"]
        assert sent[-1][0] == "MDM push certificate expires in 20 days"
        assert "same Apple Account" in sent[-1][1] and "re-sign" not in sent[-1][1]
        assert sh.check(db, datetime(2027, 1, 2)) == []
        assert sh.check(db, datetime(2027, 1, 22)) == ["push_certificate"] and "App sync has stopped" in sent[-1][1]
    finally:
        db.close()


def test_nothing_recorded_without_a_channel(env):
    from app.services import signing_health as sh
    from app import models as m
    db = _db()
    try:
        sh.set_manual(db, {"profile_expires_at": "2027-01-05"})
        assert sh.check(db, datetime(2027, 1, 1)) == []
        assert db.get(m.SigningState, 1).profile_notified_level is None
    finally:
        db.close()


def test_scheduler_survives_errors(env, monkeypatch):
    from app.services import signing_health as sh
    calls = []

    def boom(db, now=None):
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(sh, "check", boom)
    monkeypatch.setattr(sh, "CHECK_SECONDS", 0.01)
    assert sh.start_scheduler() is True
    try:
        deadline = time.time() + 5
        while len(calls) < 3 and time.time() < deadline:
            time.sleep(0.01)
        assert len(calls) >= 3 and sh._thread.is_alive()
        assert sh.start_scheduler() is False  # already running
    finally:
        sh.stop_scheduler()
    assert not sh._thread.is_alive()
