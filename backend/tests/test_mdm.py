"""App sync with a simulated device (docs/api-contract.md › App sync)."""
import plistlib
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from sqlalchemy import select

from app import db as dbm, models as m
from app.services import jobs, mdm, mdm_push
from conftest import H, login, make_ipa

UDID = "00008150-001122334455667E"
TOPIC = "com.apple.mgmt.External.11111111-2222-3333-4444-555555555555"


def push_files(tmp_path, uid=TOPIC):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.USER_ID, uid), x509.NameAttribute(NameOID.COMMON_NAME, "APSP:test")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=9)).sign(key, hashes.SHA256()))
    (tmp_path / "push.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "push.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                          serialization.NoEncryption()))


@pytest.fixture
def pushes(client, monkeypatch, tmp_path):
    """App sync turned on; collects the pushes instead of sending them."""
    push_files(tmp_path)
    monkeypatch.setenv("MDM_ENABLED", "1")
    monkeypatch.setenv("MDM_PUSH_CERT_PATH", str(tmp_path / "push.pem"))
    monkeypatch.setenv("MDM_PUSH_KEY_PATH", str(tmp_path / "push.key"))
    sent = []
    monkeypatch.setattr(mdm_push, "wake", lambda token, magic: sent.append((token, magic)))
    return sent


def publish(client, bundle="com.example.app", version="1.0", build="7") -> tuple[int, int]:
    login(client, "admin@example.com", True)
    v = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa(bundle, version, build))}, headers=H).json()
    client.post(f"/api/admin/versions/{v['id']}/sign", headers=H)
    jobs.wait_all(10)
    assert client.post(f"/api/admin/versions/{v['id']}/publish", headers=H).status_code == 200
    return v["app_id"], v["id"]


def own_device(client, email="u@example.com", udid=UDID, status="approved") -> int:
    login(client, email)
    db = dbm.SessionLocal()
    d = m.Device(udid=udid, name="d", model="iPhone18,1", status=status, user_id=db.query(m.User).filter_by(email=email).one().id)
    db.add(d)
    db.commit()
    did = d.id
    db.close()
    return did


class Phone:
    """What iOS does with the profile."""

    def __init__(self, client, udid=UDID):
        self.client, self.udid = client, udid
        r = client.get("/api/mdm/profile")
        assert r.status_code == 200 and r.headers["content-type"] == "application/x-apple-aspen-config"
        self.profile = plistlib.loads(r.content)
        self.identity, self.mdm = self.profile["PayloadContent"]

    def _put(self, url, message):
        u = urlsplit(url)
        assert f"{u.scheme}://{u.netloc}" == "https://store.example.com"
        cookies = list(self.client.cookies.jar)
        self.client.cookies.clear()  # iOS sends none
        r = self.client.put(u.path, content=plistlib.dumps({"UDID": self.udid, **message}))
        for c in cookies:
            self.client.cookies.jar.set_cookie(c)
        return r

    def check_in(self, kind, **kw):
        return self._put(self.mdm["CheckInURL"], {"MessageType": kind, "Topic": TOPIC, **kw})

    def say(self, status, **kw):
        r = self._put(self.mdm["ServerURL"], {"Status": status, **kw})
        assert r.status_code == 200, r.text
        return plistlib.loads(r.content) if r.content else None

    def enroll(self):
        assert self.check_in("Authenticate").status_code == 200
        assert self.check_in("TokenUpdate", Token=b"\x01" * 32, PushMagic="MAGIC", UnlockToken=b"secret-unlock").status_code == 200
        return self

    def answer(self, *apps):
        command = self.say("Idle")
        assert self.say("Acknowledged", CommandUUID=command["CommandUUID"], InstalledApplicationList=list(apps)) is None
        return command["Command"]


def item(bundle="com.example.app", version="1.0", build="7", **kw):
    return {"Identifier": bundle, "ShortVersion": version, "Version": build, "Installing": False, "AppStoreVendable": False, **kw}


def installs(client, device_id):
    return [(i["app_id"], i["version_id"], i["version"]) for i in client.get("/api/installs", params={"device_id": device_id}).json()]


def change(model, **values):
    db = dbm.SessionLocal()
    for row in db.scalars(select(model)):
        for k, v in values.items():
            setattr(row, k, v)
    db.commit()
    db.close()


def test_the_profile_asks_for_one_right_only(client, pushes):
    own_device(client)
    p = Phone(client)
    assert p.mdm["AccessRights"] == 256 and p.mdm["Topic"] == TOPIC and p.mdm["CheckOutWhenRemoved"] is True
    assert [c["PayloadType"] for c in p.profile["PayloadContent"]] == ["com.apple.security.pkcs12", "com.apple.mdm"]
    assert p.mdm["IdentityCertificateUUID"] == p.identity["PayloadUUID"]
    key, cert, _ = pkcs12.load_key_and_certificates(p.identity["PayloadContent"], p.identity["Password"].encode())
    assert key.public_key() == cert.public_key()
    assert Phone(client).mdm["ServerURL"] != p.mdm["ServerURL"]


def test_sync_replaces_what_the_store_assumed(client, pushes):
    a, a1 = publish(client)
    b, b1 = publish(client, "com.example.other")
    c, _ = publish(client, "com.example.third")
    d = own_device(client)
    client.put(f"/api/installs/{b}", json={"device_id": d, "version_id": b1}, headers=H)
    change(m.Install, installed_at=m.utcnow() - timedelta(hours=1))
    phone = Phone(client).enroll()
    mdm.push_due()
    assert pushes == [("01" * 32, "MAGIC")]
    command = phone.answer(item(), item("com.example.third", "0.9", "3"), item("com.bank.app", "5"))
    assert command["RequestType"] == "InstalledApplicationList"
    assert command["Identifiers"] == ["com.example.app", "com.example.other", "com.example.third"]  # never "all apps"
    # found; not there any more; a version the store never had; and nothing about the bank
    assert installs(client, d) == [(a, a1, "1.0"), (c, None, "0.9")]
    db = dbm.SessionLocal()
    assert "com.bank.app" not in str([r.__dict__ for t in (m.Install, m.AuditLog, m.MdmEnrollment) for r in db.scalars(select(t))])
    db.close()
    assert client.get("/api/devices/mine").json()[0]["app_sync"]["last_sync_at"]
    assert phone.say("Idle") is None  # nothing more to ask until the next push


def test_known_version_keeps_when_it_was_signed(client, pushes):
    app_id, vid = publish(client)
    d = own_device(client)
    client.put(f"/api/installs/{app_id}", json={"device_id": d, "version_id": vid}, headers=H)
    then = datetime(2026, 1, 1)
    change(m.Install, signed_at=then)
    Phone(client).enroll().answer(item())
    assert client.get("/api/installs", params={"device_id": d}).json()[0]["signed_at"] == "2026-01-01T00:00:00Z"


def test_app_store_copy_does_not_count(client, pushes):
    publish(client)
    d = own_device(client)
    Phone(client).enroll().answer(item(AppStoreVendable=True))
    assert installs(client, d) == []


def test_a_running_download_is_kept_and_asked_about_again(client, pushes):
    app_id, vid = publish(client)
    d = own_device(client)
    client.put(f"/api/installs/{app_id}", json={"device_id": d, "version_id": vid}, headers=H)
    phone = Phone(client).enroll()
    for apps in ([], [item(Installing=True, ShortVersion="")]):
        change(m.MdmEnrollment, next_sync_at=m.utcnow())
        phone.answer(*apps)
        assert installs(client, d) == [(app_id, vid, "1.0")]
        db = dbm.SessionLocal()
        assert db.scalar(select(m.MdmEnrollment.next_sync_at)) < m.utcnow() + timedelta(minutes=3)
        db.close()


def test_overridden_bundle_id_is_asked_for(client, pushes):
    app_id, _ = publish(client)
    client.patch(f"/api/admin/apps/{app_id}", json={"signing_bundle_id": "com.me.app"}, headers=H)
    v = client.get("/api/admin/versions").json()[0]["id"]
    client.post(f"/api/admin/versions/{v}/sign", headers=H)
    jobs.wait_all(10)
    d = own_device(client)
    assert Phone(client).enroll().answer(item("com.me.app"))["Identifiers"] == ["com.me.app"]
    assert installs(client, d) == [(app_id, v, "1.0")]


def test_no_apps_means_no_question(client, pushes):
    own_device(client)
    assert Phone(client).enroll().say("Idle") is None


def test_only_the_users_own_approved_device(client, pushes):
    own_device(client, "other@example.com", "00008150-00000000000000AA")
    own_device(client, udid="00008150-00000000000000BB", status="pending")
    own_device(client)
    for udid in ("00008150-00000000000000AA", "00008150-00000000000000BB", "00008150-00000000000000CC", ""):
        assert Phone(client, udid).check_in("Authenticate").status_code == 403
    phone = Phone(client, UDID.lower())
    assert phone.check_in("TokenUpdate", Token=b"\x01" * 32, PushMagic="x").status_code == 403  # not before Authenticate
    phone.enroll()
    phone.udid = "00008150-00000000000000AA"  # another device with a copied profile
    assert phone.check_in("Authenticate").status_code == 403
    assert client.put(urlsplit(phone.mdm["ServerURL"]).path, content=plistlib.dumps({"UDID": phone.udid, "Status": "Idle"})).status_code == 403


def test_profile_expires_unless_installed(client, pushes):
    own_device(client)
    phone = Phone(client)
    change(m.MdmEnrollment, created_at=m.utcnow() - timedelta(minutes=61))
    assert phone.check_in("Authenticate").status_code == 403


def test_answers_to_questions_never_asked_are_ignored(client, pushes):
    publish(client)
    d = own_device(client)
    phone = Phone(client).enroll()
    phone.say("Acknowledged", CommandUUID="made-up", InstalledApplicationList=[item()])
    assert installs(client, d) == []
    assert phone.say("NotNow", CommandUUID="x") is None
    command = phone.say("Idle")
    assert phone.say("Error", CommandUUID=command["CommandUUID"], ErrorChain=[]) is None
    assert installs(client, d) == []


def test_removing_the_profile_ends_it(client, pushes, monkeypatch):
    d = own_device(client)
    phone = Phone(client).enroll()
    assert client.get("/api/devices/mine").json()[0]["app_sync"] == {"last_sync_at": None}
    assert phone.check_in("CheckOut").status_code == 200
    assert client.get("/api/devices/mine").json()[0]["app_sync"] is None
    assert phone.check_in("Authenticate").status_code == 403
    # or iOS could not say so, and Apple tells us
    Phone(client).enroll()
    monkeypatch.setattr(mdm_push, "wake", lambda *a: (_ for _ in ()).throw(mdm_push.Unregistered("Unregistered")))
    mdm.push_due()
    assert client.post(f"/api/devices/{d}/sync", headers=H).status_code == 409


def test_installing_it_again_replaces_the_old_one(client, pushes):
    own_device(client)
    old, new = Phone(client).enroll(), Phone(client).enroll()
    assert old.check_in("CheckOut").status_code == 403
    assert new.say("Idle") is None
    db = dbm.SessionLocal()
    assert len(db.scalars(select(m.MdmEnrollment)).all()) == 1
    db.close()


def test_sync_on_request(client, pushes):
    publish(client)
    d = own_device(client)
    assert client.post(f"/api/devices/{d}/sync", headers=H).status_code == 409
    phone = Phone(client).enroll()
    mdm.push_due()
    phone.answer(item())
    assert client.post(f"/api/devices/{d}/sync", headers=H).status_code == 202 and len(pushes) == 1  # just asked
    change(m.MdmEnrollment, last_push_at=m.utcnow() - timedelta(minutes=2))
    assert client.post(f"/api/devices/{d}/sync", headers=H).status_code == 202 and len(pushes) == 2
    assert phone.answer(item())["RequestType"] == "InstalledApplicationList"
    assert client.post(f"/api/devices/{d}/sync").status_code == 403
    login(client, "other@example.com")
    assert client.post(f"/api/devices/{d}/sync", headers=H).status_code == 404


def test_asked_again_after_a_download(client, pushes):
    app_id, _ = publish(client)
    d = own_device(client)
    phone = Phone(client).enroll()
    mdm.push_due()
    phone.answer()
    mdm.push_due()
    assert len(pushes) == 1
    link = client.post(f"/api/apps/{app_id}/install-link", json={"device_id": d}, headers=H).json()["manifest_url"]
    client.get(plistlib.loads(client.get(link).content)["items"][0]["assets"][0]["url"])
    db = dbm.SessionLocal()
    assert timedelta(minutes=1) < db.scalar(select(m.MdmEnrollment.next_sync_at)) - m.utcnow() <= timedelta(minutes=2)
    db.close()


def test_admins_see_how_many_and_which_synced_devices(client, pushes, monkeypatch):
    app_id, v1 = publish(client)
    own_device(client)
    Phone(client).enroll().answer(item())
    other = own_device(client, "kim@example.com", "00008150-00000000000000AA")  # no app sync: a number, not a name
    client.put(f"/api/installs/{app_id}", json={"device_id": other, "version_id": v1}, headers=H)
    unsynced = own_device(client, "new@example.com", "00008150-00000000000000BB")
    Phone(client, "00008150-00000000000000BB").enroll()  # has the profile, but hasn't answered yet
    client.put(f"/api/installs/{app_id}", json={"device_id": unsynced, "version_id": v1}, headers=H)
    assert client.get(f"/api/admin/apps/{app_id}/installs").status_code == 403
    publish(client, version="1.1")  # and logs the admin in
    r = client.get(f"/api/admin/apps/{app_id}/installs").json()
    assert (r["devices"], r["synced"]) == (3, 1) == tuple(client.get("/api/admin/apps").json()[0]["installs"].values())
    on, = r["on"]
    assert (on["device_name"], on["user_email"], on["version"], on["is_live"]) == ("d", "u@example.com", "1.0", False)
    assert on["last_sync_at"]
    change(m.Device, status="disabled")
    assert client.get(f"/api/admin/apps/{app_id}/installs").json() == {"devices": 0, "synced": 0, "on": []}
    change(m.Device, status="approved")
    monkeypatch.setenv("MDM_ENABLED", "0")
    r = client.get(f"/api/admin/apps/{app_id}/installs").json()
    assert (r["devices"], r["synced"], r["on"]) == (3, 0, [])
    assert client.get("/api/admin/apps/999/installs").status_code == 404


def test_off_by_default(client):
    login(client)
    assert client.get("/api/app-sync").json() == {"available": False}
    assert client.get("/api/mdm/profile").status_code == 404
    assert client.put("/api/mdm/checkin/x", content=b"").status_code == 404


def test_profile_needs_a_login_a_device_and_a_certificate(client, pushes, tmp_path):
    assert client.get("/api/mdm/profile").headers["location"] == "/auth/login?next=/register"
    login(client)
    assert client.get("/api/mdm/profile").status_code == 409
    own_device(client)
    assert client.get("/api/app-sync").json() == {"available": True}
    push_files(tmp_path, "com.example.not-mdm")
    assert client.get("/api/app-sync").json() == {"available": False}
    assert client.get("/api/mdm/profile").status_code == 503
    (tmp_path / "push.pem").unlink()
    assert client.get("/api/mdm/profile").status_code == 503


@pytest.mark.parametrize("body", [b"", b"nonsense", plistlib.dumps(["x"])])
def test_malformed_messages(client, pushes, body):
    own_device(client)
    assert client.put(urlsplit(Phone(client).mdm["CheckInURL"]).path, content=body).status_code == 400


def test_secrets_are_not_stored(client, pushes):
    own_device(client)
    token = Phone(client).enroll().mdm["ServerURL"].rsplit("/", 1)[1]
    db = dbm.SessionLocal()
    e = db.scalar(select(m.MdmEnrollment))
    assert token not in str(e.__dict__) and "secret-unlock" not in str(e.__dict__) and b"secret-unlock".hex() not in str(e.__dict__)
    db.close()


@pytest.mark.parametrize("status,body,error", [
    (200, None, None), (410, {"reason": "Unregistered"}, mdm_push.Unregistered), (400, {"reason": "BadDeviceToken"}, mdm_push.Unregistered),
    (403, {"reason": "BadCertificate"}, mdm_push.PushError), (503, None, mdm_push.PushError)])
def test_push_request(env, monkeypatch, tmp_path, status, body, error):
    push_files(tmp_path)
    monkeypatch.setenv("MDM_PUSH_CERT_PATH", str(tmp_path / "push.pem"))
    monkeypatch.setenv("MDM_PUSH_KEY_PATH", str(tmp_path / "push.key"))
    mdm_push._make_client().close()  # the real client accepts this certificate and key
    seen = []

    def apple(request):
        seen.append(request)
        return httpx.Response(status, json=body) if body else httpx.Response(status)

    monkeypatch.setattr(mdm_push, "_client", None)
    monkeypatch.setattr(mdm_push, "_make_client", lambda: httpx.Client(transport=httpx.MockTransport(apple)))
    if error:
        with pytest.raises(error) as caught:
            mdm_push.wake("ab" * 32, "MAGIC")
        assert error is mdm_push.Unregistered or not isinstance(caught.value, mdm_push.Unregistered)
    else:
        mdm_push.wake("ab" * 32, "MAGIC")
    r = seen[0]
    assert str(r.url) == "https://api.push.apple.com/3/device/" + "ab" * 32
    assert r.headers["apns-topic"] == TOPIC and r.headers["apns-push-type"] == "mdm" and r.read() == b'{"mdm":"MAGIC"}'
    monkeypatch.setattr(mdm_push, "_client", None)


def test_refused_certificate_is_not_called_a_network_problem(env, monkeypatch, tmp_path):
    push_files(tmp_path)
    monkeypatch.setenv("MDM_PUSH_CERT_PATH", str(tmp_path / "push.pem"))
    monkeypatch.setenv("MDM_PUSH_KEY_PATH", str(tmp_path / "push.key"))

    def hang_up(request):
        raise httpx.ReadError("[SSL: TLSV1_ALERT_UNKNOWN_CA] tlsv1 alert unknown ca")  # what Apple's server really does

    monkeypatch.setattr(mdm_push, "_client", None)
    monkeypatch.setattr(mdm_push, "_make_client", lambda: httpx.Client(transport=httpx.MockTransport(hang_up)))
    with pytest.raises(mdm_push.PushError, match="refused the MDM push certificate"):
        mdm_push.wake("ab" * 32, "MAGIC")
    monkeypatch.setattr(mdm_push, "_client", None)
