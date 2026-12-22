import hashlib
import json
import os
import plistlib
import re
import time
from urllib.parse import urlparse, parse_qs

import httpx
import pytest

from app import auth, db as dbm, models as m
from app.services import jobs, source_sync, notify, install_tokens, ipa_info
from conftest import H, give_approved_device, login, make_ipa, fake_udid_body


def new_device(client, udid="00008030-001234567890002E", name="Alice's iPhone"):
    login(client, "u@example.com")
    prof = client.get("/register/profile")
    tok = plistlib.loads(prof.content)["PayloadContent"]["Challenge"]
    r = client.post(f"/register/udid?token={tok}", content=fake_udid_body(udid, name))
    assert r.status_code == 301
    return tok


def db_session():
    return dbm.SessionLocal()


def seed_published(env_tmp=None, version="1.0", signed=True):
    """Insert a published app version with a raw IPA on disk."""
    from app.config import settings
    ipa = make_ipa(version=version)
    sha = hashlib.sha256(ipa).hexdigest()
    os.makedirs(os.path.join(settings.storage_dir, "raw"), exist_ok=True)
    with open(os.path.join(settings.storage_dir, "raw", f"{sha}.ipa"), "wb") as f:
        f.write(ipa)
    db = db_session()
    app = db.query(m.App).filter_by(bundle_id="com.example.app").first()
    if not app:
        app = m.App(bundle_id="com.example.app", name="Demo")
        db.add(app)
        db.flush()
    v = m.AppVersion(app_id=app.id, version=version, build_version="7", status="published",
                     sha256=sha, size=len(ipa))
    db.add(v)
    db.commit()
    ids = (app.id, v.id)
    db.close()
    return ids


# ---------------- auth ----------------

def test_healthz(client, monkeypatch):
    assert client.get("/healthz").json() == {"ok": True, "version": "0.0.0+dev"}
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    assert client.get("/healthz").json()["version"] == "1.2.3"
    assert 'ipa_store_build_info{version="1.2.3"} 1.0' in client.get("/metrics").text


def test_api_requires_session(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me").json() == {"detail": "not authenticated"}
    assert client.get("/api/apps").status_code == 401
    assert client.get("/api/admin/devices").status_code == 401
    assert client.post("/api/admin/resign-all", headers=H).status_code == 401


def test_admin_requires_admin(user_client):
    assert user_client.get("/api/admin/devices").status_code == 403
    assert user_client.post("/api/admin/resign-all", headers=H).status_code == 403
    assert user_client.get("/api/me").json()["is_admin"] is False


def test_admin_ok(admin_client):
    me = admin_client.get("/api/me").json()
    assert me["is_admin"] is True and me["email"] == "admin@example.com"
    assert admin_client.get("/api/admin/devices").status_code == 200


def test_csrf_header_required(admin_client):
    assert admin_client.post("/api/admin/resign-all").status_code == 403
    assert admin_client.post("/api/admin/resign-all", headers=H).status_code == 202


def test_dev_login_disabled_by_default(client, monkeypatch):
    monkeypatch.setenv("ALLOW_DEV_LOGIN", "0")
    assert client.get("/auth/dev-login?email=a@b.c&admin=1").status_code == 404
    monkeypatch.delenv("ALLOW_DEV_LOGIN")
    assert client.get("/auth/dev-login?email=a@b.c&admin=1").status_code == 404


def test_dev_login_next_open_redirect_guard(client):
    r = client.get("/auth/dev-login", params={"next": "https://evil.com/x"})
    assert r.headers["location"] == "/apps"
    r = client.get("/auth/dev-login", params={"next": "//evil.com"})
    assert r.headers["location"] == "/apps"
    r = client.get("/auth/dev-login", params={"next": "/install/3"})
    assert r.headers["location"] == "/install/3"


def test_logout(user_client):
    assert user_client.get("/auth/logout").status_code == 405  # a link or image cannot log users out
    assert user_client.post("/auth/logout").status_code == 403  # CSRF header required
    assert user_client.get("/api/me").status_code == 200
    r = user_client.post("/auth/logout", headers=H)
    assert r.status_code == 200 and r.json() == {"redirect": None}  # dev login: no IdP session to end
    assert user_client.get("/api/me").status_code == 401


def test_oidc_admin_claim():
    from app import auth
    assert auth.claim_is_admin({"groups": ["a", "ipa-store-admins"]})
    assert auth.claim_is_admin({"groups": "ipa-store-admins"})
    assert not auth.claim_is_admin({"groups": ["a"]})
    assert not auth.claim_is_admin({})


def test_path_ids_must_be_ints(admin_client):
    assert admin_client.get("/api/admin/jobs/abc").status_code == 422
    assert admin_client.post("/api/admin/devices/1;drop/approve", headers=H).status_code in (404, 422)


# ---------------- registration ----------------

def test_profile_requires_login(client):
    r = client.get("/register/profile")
    assert r.status_code == 302 and r.headers["location"] == "/auth/login?next=/register"


def test_profile_generation(user_client):
    r = user_client.get("/register/profile")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-apple-aspen-config")
    assert 'filename="register-device.mobileconfig"' in r.headers["content-disposition"]
    p = plistlib.loads(r.content)
    assert p["PayloadType"] == "Profile Service"
    c = p["PayloadContent"]
    assert c["DeviceAttributes"] == ["UDID", "PRODUCT", "VERSION", "SERIAL", "DEVICE_NAME"]
    q = parse_qs(urlparse(c["URL"]).query)
    assert c["URL"].startswith("https://store.example.com/register/udid?token=")
    assert q["token"][0] == c["Challenge"] and len(c["Challenge"]) >= 40


def test_udid_callback_creates_pending_and_token_single_use(user_client):
    tok = new_device(user_client)
    db = db_session()
    d = db.query(m.Device).one()
    assert d.status == "pending" and d.udid == "00008030-001234567890002E"
    assert d.model == "iPhone14,5" and d.os_version == "17.4.1" and d.name == "Alice's iPhone"
    assert d.user_id is not None
    db.close()
    # iOS retrying with the same device (the user tapped Install again) gets the first answer (issue #9)
    r = user_client.post(f"/register/udid?token={tok}", content=fake_udid_body())
    assert r.status_code == 301 and r.headers["location"].endswith("/register?status=pending&device=1")
    # the used token cannot enroll a different device
    r = user_client.post(f"/register/udid?token={tok}", content=fake_udid_body("00008030-00123456789000FF"))
    assert r.status_code == 400
    db = db_session()
    assert db.query(m.Device).count() == 1
    db.close()
    r = user_client.get("/register/profile")
    assert r.status_code == 200


def test_udid_callback_redirect_location_and_no_session_needed(user_client):
    prof = user_client.get("/register/profile")
    tok = plistlib.loads(prof.content)["PayloadContent"]["Challenge"]
    user_client.cookies.clear()  # iOS sends no cookies
    r = user_client.post(f"/register/udid?token={tok}", content=fake_udid_body())
    assert r.status_code == 301
    assert r.headers["location"] == "https://store.example.com/register?status=pending&device=1"


def test_udid_bad_token_and_garbage(user_client):
    assert user_client.post("/register/udid?token=nope", content=fake_udid_body()).status_code == 400
    assert user_client.post("/register/udid", content=fake_udid_body()).status_code == 400
    prof = user_client.get("/register/profile")
    tok = plistlib.loads(prof.content)["PayloadContent"]["Challenge"]
    assert user_client.post(f"/register/udid?token={tok}", content=b"garbage").status_code == 400


def test_expired_token(user_client):
    prof = user_client.get("/register/profile")
    tok = plistlib.loads(prof.content)["PayloadContent"]["Challenge"]
    db = db_session()
    t = db.query(m.RegistrationToken).filter_by(token=tok).one()
    t.expires_at = m.utcnow().replace(year=2000)
    db.commit()
    db.close()
    assert user_client.post(f"/register/udid?token={tok}", content=fake_udid_body()).status_code == 400


def test_reregistration_keeps_status_and_owner(client):
    new_device(client)
    db = db_session()
    d = db.query(m.Device).one()
    d.status = "approved"
    db.commit()
    db.close()
    login(client, "other@example.com")
    tok = plistlib.loads(client.get("/register/profile").content)["PayloadContent"]["Challenge"]
    assert client.post(f"/register/udid?token={tok}", content=fake_udid_body(name="Renamed")).status_code == 301
    db = db_session()
    d = db.query(m.Device).one()
    assert d.status == "approved" and d.name == "Alice's iPhone"  # another account changes nothing
    assert d.user.email == "u@example.com"
    db.close()


def test_users_see_only_own_devices(client):
    new_device(client, udid="B" * 40)
    login(client, "second@example.com")
    assert client.get("/api/devices/mine").json() == []
    login(client, "u@example.com")
    mine = client.get("/api/devices/mine").json()
    assert len(mine) == 1 and mine[0]["udid"] == "B" * 40


# ---------------- approve / quota / export ----------------

def test_approve_triggers_resign_job(client, env):
    new_device(client)
    app_id, vid = seed_published()
    login(client, "admin@example.com", True)
    dev_id = client.get("/api/admin/devices").json()["devices"][0]["id"]
    r = client.post(f"/api/admin/devices/{dev_id}/approve", headers=H)
    assert r.status_code == 202
    body = r.json()
    assert body["device"]["status"] == "approved" and body["job_id"]
    assert body["quota"]["counted"] == 1
    assert jobs.wait_all(20)
    job = client.get(f"/api/admin/jobs/{body['job_id']}").json()
    assert job["kind"] == "resign_all" and job["status"] == "succeeded", job
    assert "hunter2-secret" not in job["log"]
    assert os.path.exists(os.path.join(os.environ["STORAGE_DIR"], "signed", f"{vid}.ipa"))
    argv = json.loads(env['argv_log'].read_text().splitlines()[0])
    assert argv[:2] == ["-f", "-k"] and "-m" in argv and "-o" in argv
    assert "-p" not in argv and "hunter2-secret" not in json.dumps(argv)  # never on the command line
    assert json.loads((env["tmp"] / "zsign-env.jsonl").read_text().splitlines()[0])["password"] == "hunter2-secret"
    assert argv[-1].endswith(".ipa") and "/raw/" in argv[-1]
    assert client.get("/api/admin/jobs").json()[0]["id"] == body["job_id"]
    # version stays published after re-sign
    assert client.get(f"/api/apps/{app_id}").json()["published_version"]["status"] == "published"


def test_approve_without_published_apps_has_null_job(client):
    new_device(client)
    login(client, "admin@example.com", True)
    dev_id = client.get("/api/admin/devices").json()["devices"][0]["id"]
    r = client.post(f"/api/admin/devices/{dev_id}/approve", headers=H)
    assert r.status_code == 202 and r.json()["job_id"] is None


def test_resign_failure_when_cert_missing(admin_client, monkeypatch):
    seed_published()
    monkeypatch.setenv("PROV_PATH", "/nonexistent/x.mobileprovision")
    r = admin_client.post("/api/admin/resign-all", headers=H)
    assert r.status_code == 202
    assert jobs.wait_all(20)
    job = admin_client.get(f"/api/admin/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "failed" and "hunter2-secret" not in json.dumps(job)


def _add_devices(n, status):
    db = db_session()
    start = db.query(m.Device).count()
    for i in range(n):
        db.add(m.Device(udid=f"UDID-{status}-{start + i}", name=f"d{i}", status=status))
    db.commit()
    db.close()


def test_quota_warning_at_80_and_block_at_100(admin_client):
    _add_devices(79, "approved")
    _add_devices(1, "pending")
    q = admin_client.get("/api/admin/devices").json()["quota"]
    assert q == {"counted": 79, "limit": 100, "warn_at": 80, "warning": False, "blocked": False}
    pend = [d for d in admin_client.get("/api/admin/devices").json()["devices"] if d["status"] == "pending"][0]
    r = admin_client.post(f"/api/admin/devices/{pend['id']}/approve", headers=H)
    assert r.status_code == 202 and r.json()["quota"]["warning"] is True
    _add_devices(19, "disabled")  # disabled devices still count -> 99 + ...
    _add_devices(1, "approved")
    _add_devices(1, "pending")
    q = admin_client.get("/api/admin/devices").json()["quota"]
    assert q["counted"] == 100 and q["blocked"] is True
    pend = [d for d in admin_client.get("/api/admin/devices").json()["devices"] if d["status"] == "pending"][0]
    r = admin_client.post(f"/api/admin/devices/{pend['id']}/approve", headers=H)
    assert r.status_code == 409 and r.json()["detail"] == "device limit reached"


def test_disabled_counts_and_reject_rules(admin_client):
    _add_devices(1, "approved")
    _add_devices(1, "pending")
    devs = admin_client.get("/api/admin/devices").json()["devices"]
    appr = [d for d in devs if d["status"] == "approved"][0]["id"]
    pend = [d for d in devs if d["status"] == "pending"][0]["id"]
    assert admin_client.post(f"/api/admin/devices/{appr}/disable", headers=H).json()["status"] == "disabled"
    assert admin_client.get("/api/admin/devices").json()["quota"]["counted"] == 1
    assert admin_client.post(f"/api/admin/devices/{pend}/reject", headers=H).json()["status"] == "rejected"
    assert admin_client.post(f"/api/admin/devices/{appr}/reject", headers=H).status_code == 409
    assert admin_client.post("/api/admin/devices/9999/approve", headers=H).status_code == 404


def test_export_txt_format(admin_client):
    db = db_session()
    db.add_all([m.Device(udid="U1", name="Alice\tPhone\nX", status="approved"),
                m.Device(udid="U2", name="B" * 80, status="approved"),
                m.Device(udid="U3", name="pending one", status="pending"),
                m.Device(udid="U4", name="off", status="disabled")])
    db.commit()
    db.close()
    r = admin_client.get("/api/admin/devices/export.txt")
    assert r.status_code == 200
    assert 'filename="apple-devices.txt"' in r.headers["content-disposition"]
    assert r.content == ("Device ID\tDevice Name\tDevice Platform\n"
                         "U1\tAlice Phone X\tios\n" + "U2\t" + "B" * 50 + "\tios\n").encode()
    assert b"\r" not in r.content


# ---------------- sources ----------------

SRC_URL = "https://example.com/source.json"


def source_doc(version="1.0", build="1", url="https://cdn.example.com/app.ipa"):
    return {"name": "Src", "apps": [{
        "bundleIdentifier": "com.example.app", "name": "Demo", "developerName": "Dev",
        "iconURL": "https://cdn.example.com/i.png", "localizedDescription": "desc",
        "versions": [{"version": version, "buildVersion": build, "downloadURL": url,
                      "size": 123, "date": "2024-01-01"}]}]}


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class Remote:
    def __init__(self):
        self.doc = source_doc()
        self.etag = '"v1"'
        self.ipa = make_ipa()
        self.icon = PNG
        self.requests = []

    def handler(self, request: httpx.Request):
        self.requests.append(request)
        if request.url.path == "/source.json":
            if request.headers.get("if-none-match") == self.etag:
                return httpx.Response(304)
            return httpx.Response(200, json=self.doc, headers={"ETag": self.etag})
        if request.url.path == "/app.ipa":
            return httpx.Response(200, content=self.ipa)
        if request.url.path == "/i.png":
            return httpx.Response(200, content=self.icon)
        if request.url.path == "/redir.ipa":
            return httpx.Response(302, headers={"Location": "https://evil.test/app.ipa"})
        if request.url.path == "/downgrade.ipa":
            return httpx.Response(302, headers={"Location": "http://cdn.example.com/app.ipa"})
        return httpx.Response(404)


@pytest.fixture
def remote(monkeypatch):
    r = Remote()
    monkeypatch.setattr(source_sync, "client_factory",
                        lambda: httpx.Client(transport=httpx.MockTransport(r.handler)))
    return r


def add_source(c, url=SRC_URL):
    return c.post("/api/admin/sources", json={"name": "Src", "url": url}, headers=H)


def test_source_host_allowlist(admin_client, remote):
    r = add_source(admin_client, "https://evil.test/source.json")
    assert r.status_code == 400
    r = add_source(admin_client)
    assert r.status_code == 201 and r.json()["url"] == SRC_URL
    assert len(admin_client.get("/api/admin/sources").json()) == 1


def test_source_sync_new_version_then_304_then_new_build(admin_client, remote):
    sid = add_source(admin_client).json()["id"]
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.json() == {"new_versions": 1, "not_modified": False, "auto_sign_jobs": []}
    vs = admin_client.get("/api/admin/versions?status=new").json()
    assert len(vs) == 1 and vs[0]["app_name"] == "Demo" and vs[0]["version"] == "1.0"
    assert vs[0]["download_url"] == "https://cdn.example.com/app.ipa" and vs[0]["size"] == 123
    assert admin_client.get("/api/admin/sources").json()[0]["etag"] == '"v1"'
    # second sync sends If-None-Match -> 304
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.json() == {"new_versions": 0, "not_modified": True, "auto_sign_jobs": []}
    assert remote.requests[-1].headers["if-none-match"] == '"v1"'
    # same body but no etag support -> body hash short-circuit
    remote.etag = '"v2"'
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.json() == {"new_versions": 0, "not_modified": True, "auto_sign_jobs": []}
    # new version appears
    remote.doc = source_doc("1.1", "2")
    remote.etag = '"v3"'
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.json() == {"new_versions": 1, "not_modified": False, "auto_sign_jobs": []}
    assert len(admin_client.get("/api/admin/versions").json()) == 2
    assert admin_client.get("/api/admin/versions?status=bogus").status_code == 400


def test_source_sync_legacy_format(admin_client, remote):
    remote.doc = {"apps": [{"bundleIdentifier": "com.legacy", "name": "L", "version": "2.0",
                            "downloadURL": "https://cdn.example.com/app.ipa"}]}
    sid = add_source(admin_client).json()["id"]
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["new_versions"] == 1


def test_source_sync_refused_when_host_removed(admin_client, remote, monkeypatch):
    sid = add_source(admin_client).json()["id"]
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", "other.example.org")
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.status_code == 400
    assert admin_client.get("/api/admin/sources").json()[0]["last_status"].startswith("error")
    assert remote.requests == []


def test_source_http_refused_unless_allowed(admin_client, remote, monkeypatch):
    assert add_source(admin_client, "http://example.com/source.json").status_code == 400
    monkeypatch.setenv("SOURCE_ALLOW_HTTP", "1")
    assert add_source(admin_client, "http://example.com/source.json").status_code == 201


def test_download_redirect_to_http_refused(env, remote):
    with pytest.raises(source_sync.HostNotAllowed, match="https"):
        source_sync.download_ipa("https://cdn.example.com/downgrade.ipa", os.path.join(os.environ["STORAGE_DIR"], "raw"))
    assert [r.url.path for r in remote.requests] == ["/downgrade.ipa"]


def test_download_redirect_to_disallowed_host_refused(env, remote):
    with pytest.raises(source_sync.HostNotAllowed):
        source_sync.download_ipa("https://cdn.example.com/redir.ipa", os.path.join(os.environ["STORAGE_DIR"], "raw"))


def test_sign_flow_download_sign_publish_install(admin_client, remote):
    sid = add_source(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = admin_client.get("/api/admin/versions").json()[0]["id"]
    assert admin_client.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 409
    r = admin_client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert r.status_code == 202
    assert jobs.wait_all(20)
    job = admin_client.get(f"/api/admin/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "succeeded", job
    v = admin_client.get("/api/admin/versions?status=signed").json()[0]
    assert v["sha256"] == hashlib.sha256(remote.ipa).hexdigest() and v["signed_at"]
    pub = admin_client.post(f"/api/admin/versions/{vid}/publish", headers=H)
    assert pub.status_code == 200 and pub.json()["status"] == "published"
    app_id = pub.json()["app_id"]
    assert [a["id"] for a in admin_client.get("/api/apps").json()] == [app_id]
    give_approved_device("admin@example.com")
    link = admin_client.post(f"/api/apps/{app_id}/install-link", headers=H).json()
    assert link["itms_url"].startswith("itms-services://?action=download-manifest&url=https%3A%2F%2F")
    # iOS: no cookies
    admin_client.cookies.clear()
    man = admin_client.get(link["manifest_url"])
    assert man.status_code == 200 and man.headers["content-type"].startswith("application/xml")
    pl = plistlib.loads(man.content)["items"][0]
    assert pl["metadata"]["bundle-identifier"] == "com.example.app"
    assert pl["metadata"]["kind"] == "software" and pl["metadata"]["bundle-version"] == "1.0"
    ipa_url = pl["assets"][0]["url"]
    assert pl["assets"][0]["kind"] == "software-package"
    r = admin_client.get(ipa_url)
    assert r.status_code == 200 and r.content == remote.ipa  # fake zsign copies input
    # newer version supersedes
    login(admin_client, "admin@example.com", True)
    remote.doc = source_doc("2.0", "9")
    remote.etag = '"n"'
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    v2 = [v for v in admin_client.get("/api/admin/versions?status=new").json()][0]["id"]
    admin_client.post(f"/api/admin/versions/{v2}/sign", headers=H)
    jobs.wait_all(20)
    admin_client.post(f"/api/admin/versions/{v2}/publish", headers=H)
    statuses = {v["id"]: v["status"] for v in admin_client.get("/api/admin/versions").json()}
    assert statuses == {vid: "superseded", v2: "published"}


def test_ipa_hash_reuse(env, remote):
    raw = os.path.join(os.environ["STORAGE_DIR"], "raw")
    a = source_sync.download_ipa("https://cdn.example.com/app.ipa", raw)
    b = source_sync.download_ipa("https://cdn.example.com/app.ipa", raw)
    assert a == b and len(os.listdir(raw)) == 1


def test_download_size_cap(env, remote, monkeypatch):
    monkeypatch.setattr(type(source_sync.settings), "max_download_bytes", 10)
    with pytest.raises(source_sync.SyncError):
        source_sync.download_ipa("https://cdn.example.com/app.ipa", os.path.join(os.environ["STORAGE_DIR"], "raw"))
    assert not [f for f in os.listdir(os.path.join(os.environ["STORAGE_DIR"], "raw"))]


# ---------------- manifest tokens ----------------

def test_manifest_token_invalid_expired_tampered(admin_client):
    app_id, vid = seed_published()
    from app.services import signer
    os.makedirs(os.path.dirname(signer.signed_path(vid)), exist_ok=True)
    open(signer.signed_path(vid), "wb").write(b"ipa")
    tok, _ = install_tokens.make_token(app_id, vid, 1)
    admin_client.cookies.clear()
    assert admin_client.get(f"/manifest/{app_id}.plist?t={tok}").status_code == 200
    assert admin_client.get(f"/manifest/{app_id}.plist").status_code == 403
    assert admin_client.get(f"/manifest/{app_id}.plist?t=garbage").status_code == 403
    tampered = tok[:-3] + ("AAA" if not tok.endswith("AAA") else "BBB")
    assert admin_client.get(f"/manifest/{app_id}.plist?t={tampered}").status_code == 403
    a, v, e, rest = tok.split(".", 3)
    forged = f"{a}.{v}.{int(e) + 999}.{rest}"
    assert admin_client.get(f"/manifest/{app_id}.plist?t={forged}").status_code == 403
    expired, _ = install_tokens.make_token(app_id, vid, 1, ttl=-5)
    assert admin_client.get(f"/manifest/{app_id}.plist?t={expired}").status_code == 403
    assert admin_client.get(f"/ipas/{vid}.ipa?t={expired}").status_code == 403
    # token for another app id / version
    assert admin_client.get(f"/manifest/{app_id + 1}.plist?t={tok}").status_code == 403
    assert admin_client.get(f"/ipas/{vid + 1}.ipa?t={tok}").status_code == 403
    assert admin_client.get(f"/ipas/{vid}.ipa?t={tok}").content == b"ipa"
    tok2, _ = install_tokens.make_token(9999, 9999, 1)
    assert admin_client.get(f"/manifest/9999.plist?t={tok2}").status_code == 404


def test_install_link_only_for_published(user_client):
    assert user_client.post("/api/apps/1/install-link", headers=H).status_code == 404
    assert user_client.get("/api/apps/1").status_code == 404
    assert user_client.get("/api/apps").json() == []


# ---------------- upload ----------------

def test_ipa_info_parsing_binary_and_xml():
    import io
    for binary in (True, False):
        info = ipa_info.read_info(io.BytesIO(make_ipa("com.x.y", "3.2", "45", "Name", binary)))
        assert info == {"bundle_id": "com.x.y", "version": "3.2", "build_version": "45", "name": "Name"}
    with pytest.raises(ipa_info.BadIpa):
        ipa_info.read_info(io.BytesIO(b"not a zip"))


def test_upload_ipa(admin_client):
    ipa = make_ipa("com.up.load", "5.0", "50", "Uploaded")
    r = admin_client.post("/api/admin/apps/upload", headers=H, files={"file": ("a.ipa", ipa)})
    assert r.status_code == 201
    v = r.json()
    assert v["status"] == "new" and v["version"] == "5.0" and v["build_version"] == "50"
    assert v["sha256"] == hashlib.sha256(ipa).hexdigest() and v["size"] == len(ipa)
    assert admin_client.post("/api/admin/apps/upload", headers=H, files={"file": ("a.ipa", ipa)}).status_code == 409
    assert admin_client.post("/api/admin/apps/upload", headers=H, files={"file": ("a.ipa", b"junk")}).status_code == 400
    raw = os.path.join(os.environ["STORAGE_DIR"], "raw")
    assert os.listdir(raw) == [f"{v['sha256']}.ipa"]  # temp file cleaned, nothing extracted


# ---------------- metrics / notify ----------------

def test_metrics(admin_client):
    _add_devices(2, "approved")
    _add_devices(1, "pending")
    seed_published()
    admin_client.cookies.clear()
    r = admin_client.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    t = r.text
    assert 'ipa_store_devices{status="approved"} 2.0' in t
    assert 'ipa_store_devices{status="pending"} 1.0' in t
    assert "ipa_store_device_quota_used 2.0" in t
    assert "ipa_store_apps_published 1.0" in t
    assert 'ipa_store_sign_jobs_total{kind="resign_all",status="succeeded"}' in t
    assert 'ipa_store_source_sync_total{result="ok"}' in t
    assert "ipa_store_installs_total" in t


def test_metrics_token(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "tok")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer tok"}).status_code == 200


def test_notify_noop_when_disabled(env, monkeypatch):
    called = []
    monkeypatch.setattr(notify, "_send_gotify", lambda *a: called.append(a))
    monkeypatch.setattr(notify, "_send_email", lambda *a: called.append(a))
    assert notify.enabled() is False
    assert notify.send("t", "m") is False
    assert called == []


def test_notify_gotify_when_enabled(env, monkeypatch):
    called = []
    monkeypatch.setenv("GOTIFY_URL", "http://gotify")
    monkeypatch.setenv("GOTIFY_TOKEN", "x")
    monkeypatch.setattr(notify, "_send_gotify", lambda *a: called.append(a))
    assert notify.send("t", "m") is True
    time.sleep(0.3)
    assert called == [("t", "m")]


def test_notify_failure_never_raises(env, monkeypatch):
    monkeypatch.setenv("GOTIFY_URL", "http://gotify")
    monkeypatch.setenv("GOTIFY_TOKEN", "x")
    def boom(*a): raise RuntimeError("down")
    monkeypatch.setattr(notify, "_send_gotify", boom)
    notify._run("t", "m")


# ---------------- session lifetime ----------------

def test_session_expires_after_max_age_even_when_active(user_client, monkeypatch):
    import types
    import app.deps as deps
    now = time.time()
    clock = types.SimpleNamespace(time=lambda: now + 11 * 3600)
    monkeypatch.setattr(deps, "time", clock)  # only the app's clock: the cookie signature stays valid
    assert user_client.get("/api/me").status_code == 200  # activity does not extend the lifetime
    clock.time = lambda: now + 12 * 3600 + 1
    assert user_client.get("/api/me").status_code == 401
    clock.time = lambda: now
    assert user_client.get("/api/me").status_code == 401  # the expired session was cleared
    login(user_client)
    clock.time = lambda: now + 12 * 3600 + 1
    assert user_client.get("/register/profile").status_code == 302


def test_session_without_login_time_is_rejected(client):
    from itsdangerous import TimestampSigner
    import base64, json
    raw = base64.b64encode(json.dumps({"uid": 1}).encode())
    login(client)
    client.cookies.set("session", TimestampSigner("test-secret").sign(raw).decode())
    assert client.get("/api/me").status_code == 401


# ---------------- SMTP transport security ----------------

class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None, context=None, starttls_ok=True):
        self.calls, self.context, self.starttls_ok = [("connect", host, port)], context, starttls_ok
        FakeSMTP.instances.append(self)

    def __enter__(self): return self
    def __exit__(self, *a): self.calls.append(("quit",))
    def close(self): self.calls.append(("close",))

    def starttls(self, context=None):
        if not self.starttls_ok:
            import smtplib
            raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")
        assert context is not None and context.verify_mode.name == "CERT_REQUIRED"
        self.calls.append(("starttls",))

    def login(self, u, p): self.calls.append(("login", u))
    def send_message(self, msg): self.calls.append(("send", msg["To"]))


@pytest.fixture
def smtp_env(env, monkeypatch):
    import smtplib
    FakeSMTP.instances = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", lambda *a, **k: FakeSMTP(*a, **k))
    for k, v in {"SMTP_HOST": "mail.example.com", "NOTIFY_EMAIL_TO": "ops@example.com",
                 "SMTP_USER": "bot", "SMTP_PASSWORD": "pw"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SMTP_TLS", raising=False)
    return monkeypatch


def test_smtp_starttls_then_login(smtp_env):
    notify._send_email("t", "m")
    assert [c[0] for c in FakeSMTP.instances[0].calls] == ["connect", "starttls", "login", "send", "quit"]


def test_smtp_no_login_when_starttls_unavailable(smtp_env, monkeypatch):
    import smtplib
    monkeypatch.setattr(smtplib, "SMTP", lambda *a, **k: FakeSMTP(*a, **k, starttls_ok=False))
    with pytest.raises(smtplib.SMTPNotSupportedError):
        notify._send_email("t", "m")
    assert not any(c[0] == "login" for c in FakeSMTP.instances[0].calls)


def test_smtp_ssl_mode(smtp_env):
    smtp_env.setenv("SMTP_TLS", "ssl")
    notify._send_email("t", "m")
    s = FakeSMTP.instances[0]
    assert s.context is not None and [c[0] for c in s.calls] == ["connect", "login", "send", "quit"]


def test_smtp_none_refuses_credentials(smtp_env):
    smtp_env.setenv("SMTP_TLS", "none")
    with pytest.raises(RuntimeError, match="unencrypted"):
        notify._send_email("t", "m")
    assert FakeSMTP.instances == []
    smtp_env.delenv("SMTP_USER")
    notify._send_email("t", "m")
    assert [c[0] for c in FakeSMTP.instances[0].calls] == ["connect", "send", "quit"]


# ---------------- OIDC email trust ----------------

def test_trusted_email_requires_verification(env, monkeypatch):
    assert auth.trusted_email({"email": "a@x.io", "email_verified": True}) == "a@x.io"
    assert auth.trusted_email({"email": "a@x.io", "email_verified": "true"}) == "a@x.io"
    assert auth.trusted_email({"email": "a@x.io", "email_verified": False}) == ""
    assert auth.trusted_email({"email": "a@x.io"}) == ""
    assert auth.trusted_email({"email": 5, "email_verified": True}) == ""
    monkeypatch.setenv("OIDC_REQUIRE_EMAIL_VERIFIED", "0")
    assert auth.trusted_email({"email": "a@x.io"}) == "a@x.io"


class FakeOidc:
    def __init__(self, claims):
        self.claims = claims

    async def authorize_access_token(self, request):
        return {"userinfo": self.claims}

    async def userinfo(self, token):
        return {}


def oidc_login(client, monkeypatch, claims):
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("OIDC_CLIENT_ID", "ipa-store")
    monkeypatch.setattr(auth, "get_client", lambda: FakeOidc(claims))
    return client.get("/auth/callback")


def test_unverified_email_does_not_apply_device_claim(client, monkeypatch):
    login(client, "admin@example.com", True)
    db = db_session()
    db.add(m.Device(udid="C" * 40, name="claimed", status="approved"))
    db.commit()
    did = db.query(m.Device).one().id
    db.close()
    assert client.post(f"/api/admin/devices/{did}/assign", json={"email": "victim@example.com"}, headers=H).status_code == 200
    r = oidc_login(client, monkeypatch, {"sub": "mallory", "email": "victim@example.com", "email_verified": False})
    assert r.status_code == 302
    assert client.get("/api/me").json()["email"] == ""
    assert client.get("/api/devices/mine").json() == []
    r = oidc_login(client, monkeypatch, {"sub": "victim", "email": "victim@example.com", "email_verified": True})
    assert [d["udid"] for d in client.get("/api/devices/mine").json()] == ["C" * 40]


def test_gotify_token_sent_in_header(env, monkeypatch):
    seen = {}
    monkeypatch.setenv("GOTIFY_URL", "https://gotify.example.com")
    monkeypatch.setenv("GOTIFY_TOKEN", "app-token")
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: seen.update(url=url, **kw))
    notify._send_gotify("t", "m")
    assert seen["url"] == "https://gotify.example.com/message" and "params" not in seen
    assert seen["headers"] == {"X-Gotify-Key": "app-token"}


def test_install_token_uses_derived_key(env):
    import base64, hmac as _hmac
    tok, _ = install_tokens.make_token(1, 2, 1)
    assert install_tokens.verify_token(tok) == (1, 2, 1, 0)
    payload = tok.rsplit(".", 1)[0]
    raw = base64.urlsafe_b64encode(_hmac.new(b"test-secret", payload.encode(), hashlib.sha256).digest()).decode().rstrip("=")
    assert install_tokens.verify_token(f"{payload}.{raw}") is None



# ---------------- icons ----------------

def publish_from_source(admin_client):
    sid = add_source(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = admin_client.get("/api/admin/versions").json()[0]["id"]
    admin_client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert jobs.wait_all(20)
    assert admin_client.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 200
    return sid, admin_client.get("/api/apps").json()[0]


def test_icon_cached_and_served_by_store(admin_client, remote):
    _, app = publish_from_source(admin_client)
    assert app["icon_url"] == f"/api/apps/{app['id']}/icon"
    r = admin_client.get(app["icon_url"])
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert sum(q.url.path == "/i.png" for q in remote.requests) == 1
    login(admin_client, "someone@example.com")
    assert admin_client.get(app["icon_url"]).status_code == 200
    admin_client.post("/auth/logout", headers=H)
    assert admin_client.get(app["icon_url"]).status_code == 401
    assert admin_client.get("/api/apps/999/icon").status_code in (401, 404)


def test_icon_rejects_non_images_and_disallowed_hosts(admin_client, remote, monkeypatch):
    remote.icon = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    _, app = publish_from_source(admin_client)
    assert app["icon_url"] is None
    assert admin_client.get(f"/api/apps/{app['id']}/icon").status_code == 404
    remote.doc["apps"][0]["iconURL"] = "https://evil.test/i.png"
    remote.etag = '"v9"'
    admin_client.post("/api/admin/sources/1/sync", headers=H)
    assert not any(q.url.host == "evil.test" for q in remote.requests)
    assert admin_client.get("/api/apps").json()[0]["icon_url"] is None


def test_icon_refetched_when_url_changes(admin_client, remote):
    sid, app = publish_from_source(admin_client)
    remote.doc["apps"][0]["iconURL"] = "https://cdn.example.com/i2.png"
    remote.etag = '"v2"'
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert remote.requests[-1].url.path == "/i2.png"  # 404 from the fake remote
    assert admin_client.get("/api/apps").json()[0]["icon_url"] is None
