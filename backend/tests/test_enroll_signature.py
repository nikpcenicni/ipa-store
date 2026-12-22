"""Enrollment answers signed with a device certificate, against a stand-in for Apple's device CA."""
import plistlib
import subprocess
from datetime import datetime, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.services import enroll_signature
from conftest import H, fake_udid_body, login

UDID = "00008030-001234567890002E"
PEM = serialization.Encoding.PEM


class Ca:
    """RSA-1024 and expired since 2014, like Apple's."""

    def __init__(self, tmp, name="Test Device CA", parent=None, is_ca=True):
        self.tmp, self.parent = tmp, parent
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        self.name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        issuer = parent or self
        self.cert = (x509.CertificateBuilder().subject_name(self.name).issuer_name(issuer.name)
                     .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
                     .not_valid_before(datetime(2007, 4, 16, tzinfo=timezone.utc))
                     .not_valid_after(datetime(2014, 4, 16, tzinfo=timezone.utc))
                     .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
                     .sign(issuer.key, hashes.SHA256()))

    @property
    def pem(self):
        return self.cert.public_bytes(PEM)

    def sign(self, content: bytes, chain: bytes = b"") -> bytes:
        cert, key, extra = self.tmp / "s.pem", self.tmp / "s.key", self.tmp / "chain.pem"
        cert.write_bytes(self.pem)
        key.write_bytes(self.key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        extra.write_bytes(chain)
        return subprocess.run(["openssl", "cms", "-sign", "-binary", "-nodetach", "-md", "sha1", "-outform", "DER",
                               "-signer", str(cert), "-inkey", str(key), *(["-certfile", str(extra)] if chain else [])],
                              input=content, capture_output=True, check=True).stdout


@pytest.fixture
def ca(tmp_path, monkeypatch):
    ca = Ca(tmp_path)
    (tmp_path / "ca.pem").write_bytes(ca.pem)
    monkeypatch.setattr(enroll_signature, "DEVICE_CA", str(tmp_path / "ca.pem"))
    return ca


@pytest.fixture
def phone(ca, tmp_path):
    return Ca(tmp_path, "a device", parent=ca, is_ca=False)


def token(client) -> str:
    profile = plistlib.loads(client.get("/register/profile").content)
    return profile["PayloadContent"]["URL"].split("token=")[1]


def answer(challenge, udid=UDID) -> bytes:
    return plistlib.dumps({"UDID": udid, "PRODUCT": "iPhone14,5", "VERSION": "21E236", "SERIAL": "S",
                           "DEVICE_NAME": "Phone", "CHALLENGE": challenge})


def enroll(client, body, tok):
    return client.post(f"/register/udid?token={tok}", content=body)


def mine(client):
    return client.get("/api/devices/mine").json()


def test_signed_by_a_device(user_client, phone):
    tok = token(user_client)
    assert enroll(user_client, phone.sign(answer(tok)), tok).status_code == 301
    assert [(d["udid"], d["udid_verified"]) for d in mine(user_client)] == [(UDID, True)]


def test_only_the_signed_content_counts(user_client, phone):
    tok = token(user_client)
    forged = answer(tok, "0" * 40)
    enroll(user_client, phone.sign(answer(tok)) + forged, tok)
    assert [d["udid"] for d in mine(user_client) if d["udid_verified"]] in ([], [UDID])
    assert not any(d["udid"] == "0" * 40 and d["udid_verified"] for d in mine(user_client))


@pytest.mark.parametrize("case", ["unsigned", "other token", "other ca", "tampered", "device as ca", "no openssl"])
def test_not_verified(user_client, ca, phone, tmp_path, monkeypatch, case):
    tok = token(user_client)
    body = answer(tok)
    if case == "unsigned":
        body = fake_udid_body(UDID)
    elif case == "other token":
        body = phone.sign(answer(token(user_client)))
    elif case == "other ca":  # same names, other key
        body = Ca(tmp_path, "a device", parent=Ca(tmp_path), is_ca=False).sign(body)
    elif case == "tampered":
        body = phone.sign(body).replace(UDID.encode(), b"00008030-00123456789000FF")
    elif case == "device as ca":  # a device certificate must not vouch for others
        body = Ca(tmp_path, "forged", parent=phone, is_ca=False).sign(body, chain=phone.pem)
    elif case == "no openssl":
        body = phone.sign(body)
        monkeypatch.setenv("PATH", "")
    assert enroll(user_client, body, tok).status_code == 301
    assert [d["udid_verified"] for d in mine(user_client)] == [False]


def test_required(user_client, phone, monkeypatch):
    monkeypatch.setenv("ENROLL_REQUIRE_SIGNATURE", "1")
    tok = token(user_client)
    r = enroll(user_client, fake_udid_body(UDID), tok)
    assert r.status_code == 400 and "not signed" in r.json()["detail"] and mine(user_client) == []
    assert enroll(user_client, phone.sign(answer(tok)), tok).status_code == 301  # the token was not used up


def test_enrolling_again_updates_it_and_admins_see_it(client, phone):
    login(client)
    tok = token(client)
    enroll(client, fake_udid_body(UDID), tok)
    tok = token(client)
    enroll(client, phone.sign(answer(tok)), tok)
    login(client, "admin@example.com", True)
    assert client.get("/api/admin/devices").json()["devices"][0]["udid_verified"] is True
    client.post("/api/admin/devices/import", headers=H, files={"file": ("d.csv", b"udid,name\n" + b"a" * 40 + b",Old\n")})
    assert client.get("/api/admin/devices").json()["devices"][1]["udid_verified"] is None


def test_the_bundled_ca_is_apples():
    with open(enroll_signature.DEVICE_CA, "rb") as f:
        cert = x509.load_pem_x509_certificate(f.read())
    assert cert.fingerprint(hashes.SHA256()).hex() == "76f27d00e1333bc88de0e2916c38c9a7f2b75774c25a794c092a80e3c4c66cce"
