"""App Store Connect automation against an in-memory fake of the API."""
import base64
import datetime as dt
import json
import os
import plistlib

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from conftest import H

KEY_ID, ISSUER = "ABC123DEFG", "69a6de70-0000-47e3-e053-5b8c7c11a4d1"


def b64url_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class FakeASC:
    def __init__(self, pub):
        self.pub = pub
        self.devices = {}          # id -> {udid, name, status}
        self.certs = {}            # id -> attributes
        self.profiles = {}         # id -> {name, devices, cert, bundle}
        self.bundles = {"B1": "*"}
        self.calls = []
        self.fail = None
        self.ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.n = 0

    def _id(self, p):
        self.n += 1
        return f"{p}{self.n}"

    def verify(self, request):
        tok = request.headers["Authorization"].removeprefix("Bearer ")
        h, p, sig = tok.split(".")
        raw = b64url_dec(sig)
        self.pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                        f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
        header, payload = json.loads(b64url_dec(h)), json.loads(b64url_dec(p))
        assert header == {"alg": "ES256", "kid": KEY_ID, "typ": "JWT"}
        assert payload["aud"] == "appstoreconnect-v1" and payload["iss"] == ISSUER
        assert payload["exp"] - payload["iat"] <= 1200

    def handler(self, request: httpx.Request):
        self.verify(request)
        path, method = request.url.path, request.method
        self.calls.append((method, path))
        if self.fail and self.fail[0] == method and path.startswith(self.fail[1]):
            return httpx.Response(409, json={"errors": [{"title": "Conflict", "detail": self.fail[2]}]})
        body = json.loads(request.content) if request.content else None
        q = request.url.params
        if path == "/v1/devices" and method == "GET":
            return self.page([{"id": i, "type": "devices", "attributes": {
                "udid": d["udid"], "name": d["name"], "status": d["status"], "platform": "IOS"}}
                for i, d in self.devices.items()])
        if path == "/v1/devices" and method == "POST":
            a = body["data"]["attributes"]
            assert a["platform"] == "IOS" and len(a["name"]) <= 50
            i = self._id("D")
            self.devices[i] = {"udid": a["udid"], "name": a["name"], "status": "ENABLED"}
            return httpx.Response(201, json={"data": {"id": i, "type": "devices", "attributes": {**a, "status": "ENABLED"}}})
        if path.startswith("/v1/devices/") and method == "PATCH":
            i = path.rsplit("/", 1)[1]
            self.devices[i]["status"] = body["data"]["attributes"]["status"]
            return httpx.Response(200, json={"data": {"id": i}})
        if path == "/v1/bundleIds":
            want = q["filter[identifier]"]
            return self.page([{"id": i, "attributes": {"identifier": v}} for i, v in self.bundles.items() if want in v])
        if path == "/v1/certificates" and method == "GET":
            return self.page([{"id": i, "attributes": a} for i, a in self.certs.items()])
        if path.startswith("/v1/certificates/") and method == "GET":
            i = path.rsplit("/", 1)[1]
            if i not in self.certs:
                return httpx.Response(404, json={"errors": [{"title": "Not found"}]})
            return httpx.Response(200, json={"data": {"id": i, "type": "certificates", "attributes": self.certs[i]}})
        if path == "/v1/certificates" and method == "POST":
            a = body["data"]["attributes"]
            assert a["certificateType"] == "DISTRIBUTION"
            csr = x509.load_pem_x509_csr(a["csrContent"].encode())
            now = dt.datetime.now(dt.timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(csr.subject)
                    .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Fake WWDR")]))
                    .public_key(csr.public_key()).serial_number(4242)
                    .not_valid_before(now).not_valid_after(now + dt.timedelta(days=365))
                    .sign(self.ca_key, hashes.SHA256()))
            i = self._id("C")
            attrs = {"serialNumber": "1092", "expirationDate": (now + dt.timedelta(days=365)).isoformat(),
                     "certificateType": "DISTRIBUTION"}
            self.certs[i] = attrs
            content = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()
            return httpx.Response(201, json={"data": {"id": i, "attributes": {**attrs, "certificateContent": content}}})
        if path == "/v1/profiles" and method == "POST":
            d = body["data"]
            assert d["attributes"]["profileType"] == "IOS_APP_ADHOC"
            rel = d["relationships"]
            i = self._id("P")
            self.profiles[i] = {"name": d["attributes"]["name"],
                                "devices": [x["id"] for x in rel["devices"]["data"]],
                                "cert": rel["certificates"]["data"][0]["id"], "bundle": rel["bundleId"]["data"]["id"]}
            content = base64.b64encode(plistlib.dumps({"Name": d["attributes"]["name"], "Fake": True})).decode()
            return httpx.Response(201, json={"data": {"id": i, "attributes": {
                "name": d["attributes"]["name"], "profileContent": content,
                "expirationDate": "2027-12-01T00:00:00.000+0000"}}})
        if path.startswith("/v1/profiles/") and method == "DELETE":
            self.profiles.pop(path.rsplit("/", 1)[1])
            return httpx.Response(204)
        return httpx.Response(404, json={"errors": [{"title": "Not found"}]})

    @staticmethod
    def page(data):
        return httpx.Response(200, json={"data": data, "links": {}})


@pytest.fixture
def asc_env(env, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    p8 = env["tmp"] / "certs" / "AuthKey.p8"
    p8.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    fake = FakeASC(key.public_key())
    signing = env["tmp"] / "signing"
    for k, v in {"ASC_ENABLED": "1", "ASC_KEY_ID": KEY_ID, "ASC_ISSUER_ID": ISSUER, "ASC_KEY_PATH": str(p8),
                 "ASC_SIGNING_DIR": str(signing), "ASC_API_BASE": "https://asc.test"}.items():
        monkeypatch.setenv(k, v)
    for k in ("ASC_CERTIFICATE_ID", "ASC_AUTO_SYNC", "ASC_BUNDLE_ID"):
        monkeypatch.delenv(k, raising=False)
    from app.services import asc
    monkeypatch.setattr(asc, "client_factory",
                        lambda: httpx.Client(base_url="https://asc.test", transport=httpx.MockTransport(fake.handler)))
    return {**env, "fake": fake, "signing": signing}


def register(client, udid, name="Test iPhone"):
    import plistlib as pl
    url = pl.loads(client.get("/register/profile").content)["PayloadContent"]["URL"]
    body = b"\x30\x82junk" + pl.dumps({"UDID": udid, "PRODUCT": "iPhone15,2", "VERSION": "22A", "DEVICE_NAME": name})
    assert client.post(url.replace("https://store.example.com", ""), content=body).status_code == 301


def device_id(client, udid):
    return next(d["id"] for d in client.get("/api/admin/devices").json()["devices"] if d["udid"] == udid)


def wait():
    from app.services import jobs
    assert jobs.wait_all(20)
    assert jobs.wait_all(20)  # chained jobs start from inside a job


def jobs_list(client):
    return {j["kind"]: j for j in reversed(client.get("/api/admin/jobs?limit=50").json())}


def publish_one(client):
    import io, zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Payload/A.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "com.ex.a", "CFBundleName": "A",
                                                               "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1"}))
    vid = client.post("/api/admin/apps/upload", headers=H, files={"file": ("a.ipa", b.getvalue())}).json()["id"]
    client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    wait()
    assert client.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 200


# ------------------------------------------------------------------ tests

def test_disabled_by_default(admin_client):
    s = admin_client.get("/api/admin/apple/status").json()
    assert s["enabled"] is False and s["configured"] is False
    assert admin_client.post("/api/admin/apple/sync", headers=H).status_code == 409
    assert admin_client.post("/api/admin/apple/certificate", headers=H).status_code == 409


def test_status_requires_admin(asc_env, user_client):
    assert user_client.get("/api/admin/apple/status").status_code == 403


def test_csrf_required(asc_env, admin_client):
    assert admin_client.post("/api/admin/apple/sync").status_code == 403


def test_status_reports_missing_key(asc_env, admin_client, monkeypatch):
    monkeypatch.setenv("ASC_KEY_PATH", "/nonexistent/AuthKey.p8")
    s = admin_client.get("/api/admin/apple/status").json()
    assert s["enabled"] and not s["configured"]
    assert any("ASC_KEY_PATH" in i for i in s["issues"])


def test_approve_registers_device_creates_profile_and_resigns(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    publish_one(admin_client)
    register(admin_client, "00008110-000A1B2C3D4E5F60")
    r = admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F60')}/approve", headers=H)
    assert r.status_code == 202
    wait()
    js = jobs_list(admin_client)
    assert js["apple_sync"]["status"] == "succeeded", js["apple_sync"]
    assert js["apple_sync"]["id"] == r.json()["job_id"]
    assert js["resign_all"]["status"] == "succeeded"
    assert [d["udid"] for d in fake.devices.values()] == ["00008110-000A1B2C3D4E5F60"]
    (prof,) = fake.profiles.values()
    assert prof["cert"] == "C0" and prof["bundle"] == "B1" and len(prof["devices"]) == 1
    managed = asc_env["signing"] / "adhoc.mobileprovision"
    assert plistlib.loads(managed.read_bytes())["Fake"] is True
    assert oct(managed.stat().st_mode & 0o777) == "0o600"
    # the signer used the managed profile
    last = [json.loads(line) for line in asc_env["argv_log"].read_text().splitlines()][-1]
    assert last[last.index("-m") + 1] == str(managed)
    s = admin_client.get("/api/admin/apple/status").json()
    assert s["profile"]["device_count"] == 1 and s["profile"]["managed"] and s["last_error"] is None


def test_second_sync_replaces_profile_and_disable_propagates(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    for u in ("00008110-000A1B2C3D4E5F61", "00008110-000A1B2C3D4E5F62"):
        register(admin_client, u)
        admin_client.post(f"/api/admin/devices/{device_id(admin_client, u)}/approve", headers=H)
        wait()
    assert len(fake.profiles) == 1 and len(next(iter(fake.profiles.values()))["devices"]) == 2
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F61')}/disable", headers=H)
    wait()
    statuses = {d["udid"]: d["status"] for d in fake.devices.values()}
    assert statuses["00008110-000A1B2C3D4E5F61"] == "DISABLED"
    (prof,) = fake.profiles.values()
    assert len(prof["devices"]) == 1
    assert ("DELETE", "/v1/profiles/P2") in fake.calls or ("DELETE", "/v1/profiles/P3") in fake.calls


def test_reenables_device_disabled_in_apple(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    fake.devices["DX"] = {"udid": "00008110-000A1B2C3D4E5F63", "name": "old", "status": "DISABLED"}
    register(admin_client, "00008110-000A1B2C3D4E5F63")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F63')}/approve", headers=H)
    wait()
    assert fake.devices["DX"]["status"] == "ENABLED" and len(fake.devices) == 1


def test_several_certificates_need_explicit_id(asc_env, admin_client, monkeypatch):
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    fake.certs["C9"] = {"serialNumber": "BB", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    register(admin_client, "00008110-000A1B2C3D4E5F64")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F64')}/approve", headers=H)
    wait()
    job = jobs_list(admin_client)["apple_sync"]
    assert job["status"] == "failed" and "ASC_CERTIFICATE_ID" in job["error"] and "C9" in job["error"]
    assert "ASC_CERTIFICATE_ID" in admin_client.get("/api/admin/apple/status").json()["last_error"]
    monkeypatch.setenv("ASC_CERTIFICATE_ID", "C9")
    assert admin_client.post("/api/admin/apple/sync", headers=H).status_code == 202
    wait()
    assert next(iter(fake.profiles.values()))["cert"] == "C9"


def test_apple_error_is_reported_without_secrets(asc_env, admin_client):
    fake = asc_env["fake"]
    fake.fail = ("POST", "/v1/devices", "You have reached the maximum number of devices")
    register(admin_client, "00008110-000A1B2C3D4E5F65")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F65')}/approve", headers=H)
    wait()
    job = jobs_list(admin_client)["apple_sync"]
    assert job["status"] == "failed" and "maximum number of devices" in job["error"]
    blob = json.dumps(admin_client.get("/api/admin/jobs?limit=50").json())
    assert "Bearer" not in blob and "PRIVATE KEY" not in blob and "hunter2-secret" not in blob


def test_auto_sync_off_keeps_manual_flow(asc_env, admin_client, monkeypatch):
    monkeypatch.setenv("ASC_AUTO_SYNC", "0")
    publish_one(admin_client)
    register(admin_client, "00008110-000A1B2C3D4E5F66")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F66')}/approve", headers=H)
    wait()
    assert "apple_sync" not in jobs_list(admin_client)
    assert asc_env["fake"].calls == []


def test_generate_certificate_builds_p12_and_chains_sync(asc_env, admin_client, monkeypatch):
    fake = asc_env["fake"]
    register(admin_client, "00008110-000A1B2C3D4E5F67")
    monkeypatch.setenv("ASC_AUTO_SYNC", "0")  # approve without syncing: no certificate exists yet
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F67')}/approve", headers=H)
    monkeypatch.setenv("ASC_AUTO_SYNC", "1")
    wait()
    r = admin_client.post("/api/admin/apple/certificate", headers=H)
    assert r.status_code == 202
    wait()
    js = jobs_list(admin_client)
    assert js["apple_certificate"]["status"] == "succeeded", js["apple_certificate"]
    assert js["apple_sync"]["status"] == "succeeded", js["apple_sync"]
    p12 = asc_env["signing"] / "dist.p12"
    assert oct(p12.stat().st_mode & 0o777) == "0o600"
    key, cert, _ = pkcs12.load_key_and_certificates(p12.read_bytes(), b"hunter2-secret")  # test-only check
    assert key is not None and cert.serial_number == 4242
    (cert_id,) = fake.certs
    assert next(iter(fake.profiles.values()))["cert"] == cert_id
    s = admin_client.get("/api/admin/apple/status").json()
    assert s["certificate"]["id"] == cert_id and s["certificate"]["managed"]
    assert "hunter2-secret" not in json.dumps(admin_client.get("/api/admin/jobs?limit=50").json())


def test_generate_certificate_needs_password(asc_env, admin_client, monkeypatch):
    monkeypatch.delenv("P12_PASSWORD")
    assert admin_client.post("/api/admin/apple/certificate", headers=H).status_code == 409


def test_individual_key_uses_sub(asc_env, monkeypatch):
    monkeypatch.delenv("ASC_ISSUER_ID")
    from app.services import asc
    payload = json.loads(b64url_dec(asc._token().split(".")[1]))
    assert payload["sub"] == "user" and "iss" not in payload


def test_without_a_p12_sync_says_generate_a_certificate(asc_env, admin_client):
    """Issue #10: the team's existing certificates can't sign here, so don't suggest ASC_CERTIFICATE_ID."""
    fake = asc_env["fake"]
    fake.certs["C0"] = {"serialNumber": "AA", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    fake.certs["C9"] = {"serialNumber": "BB", "expirationDate": "2099-01-01T00:00:00.000+0000"}
    os.unlink(asc_env["tmp"] / "certs" / "dist.p12")  # no P12_PATH and nothing generated yet
    assert admin_client.get("/api/admin/apple/status").json()["certificate"]["p12_present"] is False
    register(admin_client, "00008110-000A1B2C3D4E5F70")
    admin_client.post(f"/api/admin/devices/{device_id(admin_client, '00008110-000A1B2C3D4E5F70')}/approve", headers=H)
    wait()
    job = jobs_list(admin_client)["apple_sync"]
    assert job["status"] == "failed" and "Generate distribution certificate" in job["error"]
    assert "ASC_CERTIFICATE_ID" not in job["error"]
    assert len(fake.devices) == 1 and not fake.profiles  # the device is registered, no unusable profile
    del fake.certs["C9"]  # one certificate: still not one the store can sign with
    admin_client.post("/api/admin/apple/sync", headers=H)
    wait()
    assert "Generate distribution certificate" in admin_client.get("/api/admin/apple/status").json()["last_error"]
    assert not fake.profiles


def test_p12_present_in_status(asc_env, admin_client):
    assert admin_client.get("/api/admin/apple/status").json()["certificate"]["p12_present"] is True
