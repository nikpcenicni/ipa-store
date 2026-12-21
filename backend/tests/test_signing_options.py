"""Bundle-ID override at signing (zsign -b) and the p12 password passed in zsign's environment."""
import json
import os
import plistlib

from app import models as m
from app.services import jobs, signer
from conftest import H, give_approved_device, login
from test_app import db_session, seed_published
from test_entitlements import TEAM
from test_field_issues import apollo_with_extensions

NEW = "com.example.store.apollo"


def _upload(client) -> tuple[int, int]:
    login(client, "admin@example.com", True)
    r = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", apollo_with_extensions())}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()["app_id"], r.json()["id"]


def _sign(client, vid: int) -> dict:
    assert client.post(f"/api/admin/versions/{vid}/sign", headers=H).status_code == 202
    assert jobs.wait_all(20)
    return client.get("/api/admin/jobs").json()[0]


def _argv(env) -> list:
    return json.loads(env["argv_log"].read_text().splitlines()[-1])


def _patch(client, app_id, **body):
    return client.patch(f"/api/admin/apps/{app_id}", json=body, headers=H)


# ------------------------------------------------------------------ validation

def test_patch_signing_bundle_id_validation(admin_client):
    app_id, _ = seed_published()
    r = _patch(admin_client, app_id, signing_bundle_id="  com.example.other  ")
    assert r.status_code == 200 and r.json()["signing_bundle_id"] == "com.example.other"
    for bad in ("nodots", "com..example", ".com.example", "com.example.", "com.exa mple", "com.exämple",
                "com/example.x", "com.example.\nx", "a." + "b" * 160):
        assert _patch(admin_client, app_id, signing_bundle_id=bad).status_code == 400, bad
    assert admin_client.get("/api/admin/apps").json()[0]["signing_bundle_id"] == "com.example.other"
    # the app's own id, blank and null clear it
    for clear in ("com.example.app", "COM.example.APP", "  ", None):
        _patch(admin_client, app_id, signing_bundle_id="com.example.other")
        r = _patch(admin_client, app_id, signing_bundle_id=clear)
        assert r.status_code == 200 and r.json()["signing_bundle_id"] is None, clear
    # other keys leave it alone
    _patch(admin_client, app_id, signing_bundle_id="com.example.other")
    assert _patch(admin_client, app_id, category="games").json()["signing_bundle_id"] == "com.example.other"


def test_patch_signing_bundle_id_conflicts_with_other_apps(admin_client):
    app_id, _ = seed_published()
    other, _ = _upload(admin_client)
    assert _patch(admin_client, app_id, signing_bundle_id="com.christianselig.Apollo").status_code == 409
    assert _patch(admin_client, app_id, signing_bundle_id="COM.christianselig.apollo").status_code == 409
    assert _patch(admin_client, other, signing_bundle_id="com.example.taken").status_code == 200
    assert _patch(admin_client, app_id, signing_bundle_id="com.example.taken").status_code == 409
    assert _patch(admin_client, app_id, signing_bundle_id="com.example.free").status_code == 200


def test_patch_signing_bundle_id_auth_and_csrf(client):
    app_id, _ = seed_published()
    assert client.patch(f"/api/admin/apps/{app_id}", json={"signing_bundle_id": "a.b"}, headers=H).status_code == 401
    login(client)
    assert client.patch(f"/api/admin/apps/{app_id}", json={"signing_bundle_id": "a.b"}, headers=H).status_code == 403
    login(client, "admin@example.com", True)
    assert client.patch(f"/api/admin/apps/{app_id}", json={"signing_bundle_id": "a.b"}).status_code == 403
    assert client.patch("/api/admin/apps/999", json={"signing_bundle_id": "a.b"}, headers=H).status_code == 404


def test_change_is_audited_once(admin_client):
    app_id, _ = seed_published()
    _patch(admin_client, app_id, signing_bundle_id="com.example.other")
    _patch(admin_client, app_id, signing_bundle_id="com.example.other")
    _patch(admin_client, app_id, signing_bundle_id=None)
    db = db_session()
    rows = db.query(m.AuditLog).filter_by(action="app.signing_bundle_id").order_by(m.AuditLog.id).all()
    assert [r.detail for r in rows] == ["com.example.other", "(cleared)"]
    db.close()


# ------------------------------------------------------------------ signing

def test_override_passes_b_and_renames_extension_entitlements(client, env, monkeypatch):
    monkeypatch.setenv("SIGNING_TEAM_ID", TEAM)
    app_id, vid = _upload(client)
    assert _patch(client, app_id, signing_bundle_id=NEW).status_code == 200
    job = _sign(client, vid)
    assert job["status"] == "succeeded", job
    argv = _argv(env)
    assert argv[argv.index("-b") + 1] == NEW
    main = plistlib.loads((env["tmp"] / "zsign-entitlements.plist").read_bytes())
    assert main["application-identifier"] == f"{TEAM}.{NEW}"
    # the app's own keychain groups (which its code asks for) are kept, moved to the new team
    assert main["keychain-access-groups"][0] == f"{TEAM}.com.christianselig.Apollo"
    # zsign -b renames com.christianselig.Apollo.X to <NEW>.X; the per-bundle files use those ids
    files = sorted(os.listdir(env["tmp"] / "zsign-ents-dir"))
    assert files == [f"{NEW}.ApolloIntentions.plist", f"{NEW}.RebornWidgets.plist"]
    w = plistlib.loads((env["tmp"] / "zsign-ents-dir" / f"{NEW}.RebornWidgets.plist").read_bytes())
    assert w["application-identifier"] == f"{TEAM}.{NEW}.RebornWidgets"
    assert "did not apply per-bundle" not in job["log"] and "not prefixed" not in job["log"]
    assert f"bundle ID override: com.christianselig.Apollo is signed as {NEW}" in job["log"]
    app = client.get("/api/admin/apps").json()[0]
    assert app["versions"][0]["signed_bundle_id"] == NEW and app["resign_needed"] is False


def test_manifest_uses_the_signed_bundle_id(client, env):
    app_id, vid = _upload(client)
    _patch(client, app_id, signing_bundle_id=NEW)
    assert _sign(client, vid)["status"] == "succeeded"
    assert client.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 200
    give_approved_device(client.get("/api/me").json()["email"])  # install links need an approved device
    link = client.post(f"/api/apps/{app_id}/install-link", headers=H).json()
    man = plistlib.loads(client.get(link["manifest_url"]).content)
    assert man["items"][0]["metadata"]["bundle-identifier"] == NEW
    # changing the override does not change what the signed file carries until it is re-signed
    r = _patch(client, app_id, signing_bundle_id=None)
    assert r.json()["resign_needed"] is True
    man = plistlib.loads(client.get(link["manifest_url"]).content)
    assert man["items"][0]["metadata"]["bundle-identifier"] == NEW
    # re-sign all (as after a device approval) applies it
    assert client.post("/api/admin/resign-all", headers=H).status_code == 202
    assert jobs.wait_all(20)
    assert "-b" not in _argv(env)
    assert client.get("/api/admin/apps").json()[0]["resign_needed"] is False
    man = plistlib.loads(client.get(link["manifest_url"]).content)
    assert man["items"][0]["metadata"]["bundle-identifier"] == "com.christianselig.Apollo"


def test_resign_needed_ignores_unsigned_and_legacy_versions(admin_client):
    app_id, vid = seed_published()  # signed before signed_bundle_id existed: null, means bundle_id
    app = admin_client.get("/api/admin/apps").json()[0]
    assert app["resign_needed"] is False and app["versions"][0]["signed_bundle_id"] is None
    assert _patch(admin_client, app_id, signing_bundle_id="com.example.other").json()["resign_needed"] is True
    db = db_session()
    db.get(m.AppVersion, vid).status = "failed"
    db.commit()
    db.close()
    assert admin_client.get("/api/admin/apps").json()[0]["resign_needed"] is False


def test_extension_not_prefixed_by_the_main_id_is_reported():
    # an extension id that does not contain the main app's id is left alone by zsign -b, so it loses the prefix
    assert signer.renamed("com.other.widget", "com.christianselig.Apollo", NEW) == "com.other.widget"
    logs = []
    signer._check_renamed("Payload/Apollo.app/PlugIns/W.appex", "com.other.widget", NEW, logs.append)
    assert "not prefixed" in logs[0] and "PlugIns/W.appex" in logs[0]
    logs.clear()
    signer._check_renamed("Payload/Apollo.app/PlugIns/W.appex", f"{NEW}.widget", NEW, logs.append)
    assert logs == []


def test_renamed_matches_zsign_string_replace():
    # ZUtil::StringReplace replaces every occurrence, left to right, like str.replace
    assert signer.renamed("com.a.app.widget", "com.a.app", "org.b") == "org.b.widget"
    assert signer.renamed("com.a.app.widget", "com.a.app", None) == "com.a.app.widget"
    assert signer.renamed("x.com.a.app.com.a.app", "com.a.app", "n.n") == "x.n.n.n.n"


def test_override_without_team_id_still_passes_b(client, env, monkeypatch):
    monkeypatch.delenv("SIGNING_TEAM_ID", raising=False)
    app_id, vid = _upload(client)
    _patch(client, app_id, signing_bundle_id=NEW)
    job = _sign(client, vid)
    assert job["status"] == "succeeded"
    argv = _argv(env)
    assert argv[argv.index("-b") + 1] == NEW and "-e" not in argv
    assert "not prefixed" not in job["log"]


# ------------------------------------------------------------------ password in the environment

def test_password_is_passed_in_the_environment_only(client, env, monkeypatch):
    monkeypatch.setenv("ZSIGN_P12_PASSWORD", "inherited-must-not-leak")
    _, vid = _upload(client)
    job = _sign(client, vid)
    assert job["status"] == "succeeded"
    argv = _argv(env)
    assert "-p" not in argv and "hunter2-secret" not in json.dumps(argv)
    sent = json.loads((env["tmp"] / "zsign-env.jsonl").read_text().splitlines()[-1])
    assert sent["password"] == "hunter2-secret"
    assert "hunter2-secret" not in json.dumps(client.get("/api/admin/jobs").json())


def test_no_password_removes_an_inherited_one(client, env, monkeypatch):
    monkeypatch.setenv("P12_PASSWORD", "")
    monkeypatch.setenv("ZSIGN_P12_PASSWORD", "inherited-must-not-leak")
    _, vid = _upload(client)
    assert _sign(client, vid)["status"] == "succeeded"
    sent = json.loads((env["tmp"] / "zsign-env.jsonl").read_text().splitlines()[-1])
    assert sent["password"] is None


def test_failed_sign_hints_at_the_patched_zsign(client, env, monkeypatch):
    fail = env["tmp"] / "failing-zsign"
    fail.write_text("#!/bin/sh\necho \"Can't load p12 or private key file\" >&2\nexit 1\n")
    fail.chmod(0o755)
    monkeypatch.setenv("ZSIGN_BIN", str(fail))
    _, vid = _upload(client)
    job = _sign(client, vid)
    assert job["status"] == "failed"
    assert "ZSIGN_P12_PASSWORD" in job["log"] and "hunter2-secret" not in job["log"]
