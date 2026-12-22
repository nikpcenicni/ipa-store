"""Fixes for problems found on real devices: GitHub issues #8-#13."""
import io
import json
import os
import plistlib
import zipfile

from app import db as dbm, models as m
from app.services import entitlements, jobs, stats
from conftest import H, give_approved_device, login, fake_udid_body
from test_app import seed_published
from test_entitlements import APOLLO, TEAM, macho

UDID = "00008030-001234567890002E"


# ------------------------------------------------------------------ #8 per-bundle entitlements

def apollo_with_extensions() -> bytes:
    def info(bid, exe):
        return plistlib.dumps({"CFBundleIdentifier": bid, "CFBundleExecutable": exe, "CFBundleShortVersionString": "4.2.1",
                               "CFBundleVersion": "1", "CFBundleDisplayName": "Apollo"}, fmt=plistlib.FMT_BINARY)
    widgets = {"application-identifier": "OLDTEAM456.com.christianselig.Apollo.RebornWidgets",
               "keychain-access-groups": ["OLDTEAM456.com.christianselig.Apollo"],
               "com.apple.security.application-groups": ["group.com.christianselig.apollo"]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        root = "Payload/Apollo.app"
        z.writestr(f"{root}/Info.plist", info("com.christianselig.Apollo", "Apollo"))
        z.writestr(f"{root}/Apollo", macho(APOLLO))
        z.writestr(f"{root}/PlugIns/Widgets.appex/Info.plist", info("com.christianselig.Apollo.RebornWidgets", "W"))
        z.writestr(f"{root}/PlugIns/Widgets.appex/W", macho(widgets))
        z.writestr(f"{root}/PlugIns/Intents.appex/Info.plist", info("com.christianselig.Apollo.ApolloIntentions", "I"))
        z.writestr(f"{root}/PlugIns/Intents.appex/I", b"not a mach-o")
        z.writestr(f"{root}/PlugIns/Evil.appex/Info.plist", info("../../etc/passwd", "E"))
        z.writestr(f"{root}/Frameworks/Lib.framework/Info.plist", info("com.lib", "Lib"))
    return buf.getvalue()


def test_read_nested_lists_extensions_and_skips_unsafe_ids(tmp_path):
    p = tmp_path / "a.ipa"
    p.write_bytes(apollo_with_extensions())
    got = {bid: (where, ents) for where, bid, ents in entitlements.read_nested(str(p))}
    assert set(got) == {"com.christianselig.Apollo.RebornWidgets", "com.christianselig.Apollo.ApolloIntentions"}
    assert got["com.christianselig.Apollo.RebornWidgets"][0] == "Payload/Apollo.app/PlugIns/Widgets.appex"
    assert got["com.christianselig.Apollo.RebornWidgets"][1]["application-identifier"].endswith(".RebornWidgets")
    assert got["com.christianselig.Apollo.ApolloIntentions"][1] is None  # unreadable binary


def _sign(client, data: bytes):
    login(client, "admin@example.com", True)
    r = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", data)}, headers=H)
    assert r.status_code == 201, r.text
    client.post(f"/api/admin/versions/{r.json()['id']}/sign", headers=H)
    assert jobs.wait_all(20)
    return client.get("/api/admin/jobs").json()[0]


def test_extensions_get_their_own_application_identifier(client, env, monkeypatch):
    monkeypatch.setenv("SIGNING_TEAM_ID", TEAM)
    job = _sign(client, apollo_with_extensions())
    assert job["status"] == "succeeded", job
    d = env["tmp"] / "zsign-ents-dir"
    files = sorted(os.listdir(d))
    assert files == ["com.christianselig.Apollo.ApolloIntentions.plist", "com.christianselig.Apollo.RebornWidgets.plist"]
    w = plistlib.loads((d / "com.christianselig.Apollo.RebornWidgets.plist").read_bytes())
    assert w["application-identifier"] == f"{TEAM}.com.christianselig.Apollo.RebornWidgets"
    assert w["keychain-access-groups"] == [f"{TEAM}.com.christianselig.Apollo"] and w["get-task-allow"] is False
    i = plistlib.loads((d / "com.christianselig.Apollo.ApolloIntentions.plist").read_bytes())
    assert i["application-identifier"] == f"{TEAM}.com.christianselig.Apollo.ApolloIntentions"
    main = plistlib.loads((env["tmp"] / "zsign-entitlements.plist").read_bytes())
    assert main["application-identifier"] == f"{TEAM}.com.christianselig.Apollo"
    assert "did not apply per-bundle" not in job["log"]
    assert "dropped com.apple.security.application-groups" in job["log"]
    # temp files are gone
    signed = os.path.join(str(env["tmp"] / "storage"), "signed")
    assert not [f for f in os.listdir(signed) if f.startswith(".ents-")]


def test_stock_zsign_is_reported(client, env, monkeypatch):
    monkeypatch.setenv("SIGNING_TEAM_ID", TEAM)
    (env["tmp"] / "stock-zsign").write_text("")
    job = _sign(client, apollo_with_extensions())
    assert job["status"] == "succeeded"
    assert "did not apply per-bundle entitlements to" in job["log"] and "Apollo.ApolloIntentions" in job["log"]


def test_no_team_id_passes_no_directory(client, env, monkeypatch):
    monkeypatch.delenv("SIGNING_TEAM_ID", raising=False)
    _sign(client, apollo_with_extensions())
    assert not (env["tmp"] / "zsign-ents-dir").exists()


# ------------------------------------------------------------------ #9 repeated enrollment

def _token(client):
    return plistlib.loads(client.get("/register/profile").content)["PayloadContent"]["Challenge"]


def test_repeat_enrollment_same_device_repeats_status(user_client):
    tok = _token(user_client)
    first = user_client.post(f"/register/udid?token={tok}", content=fake_udid_body())
    again = user_client.post(f"/register/udid?token={tok}", content=fake_udid_body(UDID.lower()))
    assert first.status_code == again.status_code == 301
    assert again.headers["location"] == first.headers["location"] == "https://store.example.com/register?status=pending&device=1"
    db = dbm.SessionLocal()
    assert db.query(m.AuditLog).filter_by(action="device.register").count() == 1  # the retry changes nothing
    db.close()


def test_repeat_enrollment_other_device_or_expired_is_400(user_client):
    tok = _token(user_client)
    user_client.post(f"/register/udid?token={tok}", content=fake_udid_body())
    assert user_client.post(f"/register/udid?token={tok}", content=fake_udid_body("00008030-0012345678900099")).status_code == 400
    db = dbm.SessionLocal()
    rt = db.query(m.RegistrationToken).filter_by(token=tok).one()
    rt.expires_at = m.utcnow().replace(year=2000)
    db.commit()
    db.close()
    assert user_client.post(f"/register/udid?token={tok}", content=fake_udid_body()).status_code == 400


def test_garbage_on_used_token_is_400(user_client):
    tok = _token(user_client)
    user_client.post(f"/register/udid?token={tok}", content=fake_udid_body())
    assert user_client.post(f"/register/udid?token={tok}", content=b"garbage").status_code == 400


# ------------------------------------------------------------------ #13 HEAD on install URLs

def _install_urls(client):
    from app.services import signer
    _, vid = seed_published()
    os.makedirs(os.path.dirname(signer.signed_path(vid)), exist_ok=True)
    with open(signer.signed_path(vid), "wb") as f:
        f.write(b"signed ipa bytes" * 100)
    login(client, "u@example.com")
    give_approved_device("u@example.com")
    app_id = client.get("/api/apps").json()[0]["id"]
    murl = client.post(f"/api/apps/{app_id}/install-link", headers=H).json()["manifest_url"]
    murl = murl.replace("https://store.example.com", "")
    ipa_url = plistlib.loads(client.get(murl).content)["items"][0]["assets"][0]["url"]
    return murl, ipa_url.replace("https://store.example.com", "")


def test_head_on_manifest_and_ipa(client):
    murl, iurl = _install_urls(client)
    before = stats.installs
    h = client.head(murl)
    assert h.status_code == 200 and h.content == b"" and int(h.headers["content-length"]) == len(client.get(murl).content)
    assert stats.installs == before + 1  # only the GET counted
    h = client.head(iurl)
    g = client.get(iurl)
    assert h.status_code == 200 and h.content == b""
    assert h.headers["content-length"] == str(len(g.content)) and h.headers.get("accept-ranges") == "bytes"


def test_head_checks_the_token(client):
    murl, iurl = _install_urls(client)
    assert client.head(murl.split("?")[0] + "?t=bad").status_code == 403
    assert client.head(iurl.split("?")[0] + "?t=bad").status_code == 403


# ------------------------------------------------------------------ #12 App Store bundle ID conflicts

def test_admin_sets_replaces_app_and_users_see_it(client):
    seed_published()
    login(client, "admin@example.com", True)
    app_id = client.get("/api/admin/apps").json()[0]["id"]
    r = client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "  YouTube "}, headers=H)
    assert r.status_code == 200 and r.json()["replaces_app"] == "YouTube" and r.json()["versions"]
    assert client.get(f"/api/apps/{app_id}").json()["replaces_app"] == "YouTube"
    assert client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "x" * 101}, headers=H).status_code == 400
    assert client.patch(f"/api/admin/apps/{app_id}", json={}, headers=H).json()["replaces_app"] == "YouTube"
    assert client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": ""}, headers=H).json()["replaces_app"] is None
    assert client.patch("/api/admin/apps/9999", json={"replaces_app": "A"}, headers=H).status_code == 404
    assert client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "A"}).status_code == 403  # CSRF header


def test_replaces_app_is_admin_only(client):
    seed_published()
    login(client, "u@example.com")
    app_id = client.get("/api/apps").json()[0]["id"]
    assert client.get(f"/api/apps/{app_id}").json()["replaces_app"] is None
    assert client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "A"}, headers=H).status_code == 403
