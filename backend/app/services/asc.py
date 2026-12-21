"""App Store Connect API automation (opt-in: ASC_ENABLED=1).

This is the only module allowed to read the .p8 API key and to *write* signing
material (the Ad Hoc profile and the .p12 built from a certificate Apple
issues). It never reads an existing .p12 or .mobileprovision, and never logs or
returns key, certificate, profile or token contents.

Apple endpoints used: devices, bundleIds, certificates, profiles
(https://developer.apple.com/documentation/appstoreconnectapi).
"""
import base64
import json
import os
import secrets
import time
from datetime import datetime, timezone

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from sqlalchemy import select

from ..config import settings
from .. import models as m

PROFILE_FILE = "adhoc.mobileprovision"
P12_FILE = "dist.p12"
CERT_TYPES = "DISTRIBUTION,IOS_DISTRIBUTION"


class AscError(RuntimeError):
    pass


class DisabledError(AscError):
    pass


# ---------------------------------------------------------------- paths / status

def managed_path(name: str) -> str:
    return os.path.join(settings.asc_signing_dir, name)


def signing_paths() -> tuple[str, str]:
    """(p12, profile) the signer should use. Managed files win when automation is on."""
    p12, prov = settings.p12_path, settings.prov_path
    if settings.asc_enabled:
        if os.path.exists(managed_path(P12_FILE)):
            p12 = managed_path(P12_FILE)
        if os.path.exists(managed_path(PROFILE_FILE)):
            prov = managed_path(PROFILE_FILE)
    return p12, prov


def p12_available() -> bool:
    """Whether the store has a .p12 to sign with (existence only; its contents are never read)."""
    return os.path.exists(signing_paths()[0])


NO_P12 = ("the store has no .p12 yet, so it cannot sign with any of the team's existing distribution "
          "certificates (their private keys are on the machines that created them). Generate one: "
          "Admin → Devices → Generate distribution certificate")


def config_issues() -> list[str]:
    """Problems that stop automation from working. Checks existence only."""
    if not settings.asc_enabled:
        return []
    issues = []
    if not settings.asc_key_id:
        issues.append("ASC_KEY_ID is not set")
    if not os.path.exists(settings.asc_key_path):
        issues.append(f"ASC_KEY_PATH does not exist: {settings.asc_key_path}")
    if not settings.p12_password:
        issues.append("P12_PASSWORD is not set (needed to generate a certificate)")
    if not settings.asc_bundle_id:
        issues.append("ASC_BUNDLE_ID is empty")
    return issues


def get_state(db) -> m.AppleState:
    st = db.get(m.AppleState, 1)
    if st is None:
        st = m.AppleState(id=1)
        db.add(st)
        db.commit()
    return st


def require_enabled():
    if not settings.asc_enabled:
        raise DisabledError("App Store Connect automation is disabled")


# ---------------------------------------------------------------- HTTP

def client_factory() -> httpx.Client:  # tests monkeypatch this
    return httpx.Client(base_url=settings.asc_api_base, timeout=httpx.Timeout(30.0))


def _token() -> str:
    with open(settings.asc_key_path, "rb") as f:  # the only place the .p8 is read
        key = f.read()
    now = int(time.time())
    payload = {"iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"}
    if settings.asc_issuer_id:
        payload["iss"] = settings.asc_issuer_id
    else:  # individual API key
        payload["sub"] = "user"
    header = {"alg": "ES256", "kid": settings.asc_key_id, "typ": "JWT"}
    return _es256(header, payload, key)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _es256(header: dict, payload: dict, key_pem: bytes) -> str:
    key = serialization.load_pem_private_key(key_pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise AscError("ASC_KEY_PATH is not an EC (P-256) private key")
    signing_input = ".".join(_b64url(json.dumps(x, separators=(",", ":")).encode())
                             for x in (header, payload)).encode()
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    return signing_input.decode() + "." + _b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def _error(r: httpx.Response) -> str:
    try:
        errs = r.json().get("errors") or []
        msg = "; ".join(f"{e.get('title', '')}: {e.get('detail', '')}".strip(": ") for e in errs[:3])
    except ValueError:
        msg = r.text[:200]
    return f"App Store Connect {r.request.method} {r.request.url.path} -> {r.status_code}: {msg}"[:600]


class Api:
    def __init__(self):
        require_enabled()
        issues = [i for i in config_issues() if not i.startswith("P12_PASSWORD")]
        if issues:
            raise AscError("; ".join(issues))
        self.c = client_factory()
        self.c.headers["Authorization"] = f"Bearer {_token()}"

    def close(self):
        self.c.close()

    def call(self, method: str, path: str, **kw) -> dict | None:
        try:
            r = self.c.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise AscError(f"App Store Connect unreachable: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise AscError(_error(r))
        return r.json() if r.content else None

    def all(self, path: str, params: dict) -> list[dict]:
        out, url, p = [], path, {**params, "limit": 200}
        for _ in range(50):
            page = self.call("GET", url, params=p)
            out.extend(page.get("data") or [])
            url, p = (page.get("links") or {}).get("next"), None
            if not url:
                return out
        raise AscError("too many pages")


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


def _write_private(name: str, data: bytes) -> str:
    os.makedirs(settings.asc_signing_dir, mode=0o700, exist_ok=True)
    final = managed_path(name)
    tmp = f"{final}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, final)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return final


# ---------------------------------------------------------------- jobs

def _pick_certificate(api: Api, st: m.AppleState, log) -> str:
    if settings.asc_certificate_id:
        return settings.asc_certificate_id
    if st.cert_id:
        return st.cert_id
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    certs = [c for c in api.all("/v1/certificates", {"filter[certificateType]": CERT_TYPES})
             if (_ts(c["attributes"].get("expirationDate")) or now) > now]
    if not p12_available():
        # Picking (or pinning with ASC_CERTIFICATE_ID) one of these would build a profile nothing here can sign
        # for. Devices were registered above; the profile waits for a certificate the store owns.
        raise AscError(NO_P12)
    if len(certs) == 1:
        log(f"using distribution certificate {certs[0]['id']}")
        return certs[0]["id"]
    if not certs:
        raise AscError("no valid distribution certificate: generate one (Admin → Devices → Apple) "
                       "or set ASC_CERTIFICATE_ID")
    listed = ", ".join(f"{c['id']} (serial {c['attributes'].get('serialNumber')}, "
                       f"expires {c['attributes'].get('expirationDate')})" for c in certs)
    raise AscError(f"several distribution certificates; set ASC_CERTIFICATE_ID to the one matching your .p12: {listed}")


def _record_certificate(api: Api, st: m.AppleState, cert_id: str, log):
    """Store the expiry date and serial of the certificate going into the profile (for the expiry warning)."""
    try:
        a = (api.call("GET", f"/v1/certificates/{cert_id}") or {}).get("data", {}).get("attributes") or {}
    except AscError as e:
        log(f"could not read certificate {cert_id} (expiry date not updated): {e}")
        return
    expires = _ts(a.get("expirationDate"))
    if expires:
        st.cert_expires_at = expires
    if a.get("serialNumber"):
        st.cert_serial = a["serialNumber"]


def _bundle_id(api: Api) -> str:
    want = settings.asc_bundle_id
    for b in api.all("/v1/bundleIds", {"filter[identifier]": want}):
        if b["attributes"].get("identifier") == want:
            return b["id"]
    raise AscError(f"App ID with bundle identifier {want!r} not found; create it once in the portal "
                   "(docs/install/02-apple-signing.md §2.3) or set ASC_BUNDLE_ID")


def team_devices() -> list[dict]:
    """All iOS devices registered in the team: [{udid, name, status}] (status ENABLED/DISABLED)."""
    api = Api()
    try:
        return [{"udid": d["attributes"]["udid"], "name": d["attributes"].get("name") or "",
                 "status": d["attributes"].get("status")}
                for d in api.all("/v1/devices", {"filter[platform]": "IOS"})]
    finally:
        api.close()


def sync(db, log) -> int:
    """Register/enable/disable devices, regenerate the Ad Hoc profile. Returns device count."""
    st = get_state(db)
    api = Api()
    try:
        apple = {d["attributes"]["udid"].lower(): d
                 for d in api.all("/v1/devices", {"filter[platform]": "IOS"})}
        approved = db.scalars(select(m.Device).where(m.Device.status == "approved").order_by(m.Device.id)).all()
        disabled = db.scalars(select(m.Device).where(m.Device.status == "disabled")).all()
        ids = []
        for d in approved:
            a = apple.get(d.udid.lower())
            name = (d.name or d.udid)[:50]
            if a is None:
                a = api.call("POST", "/v1/devices", json={"data": {"type": "devices", "attributes": {
                    "name": name, "udid": d.udid, "platform": "IOS"}}})["data"]
                log(f"registered device {d.udid} ({name})")
            elif a["attributes"].get("status") == "DISABLED":
                api.call("PATCH", f"/v1/devices/{a['id']}", json={"data": {
                    "type": "devices", "id": a["id"], "attributes": {"status": "ENABLED"}}})
                log(f"re-enabled device {d.udid}")
            ids.append(a["id"])
        for d in disabled:
            a = apple.get(d.udid.lower())
            if a is not None and a["attributes"].get("status") == "ENABLED":
                api.call("PATCH", f"/v1/devices/{a['id']}", json={"data": {
                    "type": "devices", "id": a["id"], "attributes": {"status": "DISABLED"}}})
                log(f"disabled device {d.udid} in Apple (it still counts toward the yearly limit)")
        if not ids:
            raise AscError("no approved devices: an Ad Hoc profile needs at least one device")

        cert_id = _pick_certificate(api, st, log)
        _record_certificate(api, st, cert_id, log)
        bundle = _bundle_id(api)
        name = f"{settings.asc_profile_name} {datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
        prof = api.call("POST", "/v1/profiles", json={"data": {
            "type": "profiles",
            "attributes": {"name": name, "profileType": "IOS_APP_ADHOC"},
            "relationships": {
                "bundleId": {"data": {"type": "bundleIds", "id": bundle}},
                "certificates": {"data": [{"type": "certificates", "id": cert_id}]},
                "devices": {"data": [{"type": "devices", "id": i} for i in ids]},
            }}})["data"]
        content = prof["attributes"].get("profileContent")
        if not content:
            raise AscError("App Store Connect returned a profile without content")
        _write_private(PROFILE_FILE, base64.b64decode(content))
        log(f"created profile {name!r} with {len(ids)} device(s)")

        old = st.profile_id
        st.profile_id, st.profile_name = prof["id"], name
        st.profile_expires_at = _ts(prof["attributes"].get("expirationDate"))
        st.profile_device_count = len(ids)
        st.last_sync_at, st.last_error = m.utcnow(), None
        db.commit()
        if old and old != prof["id"]:
            try:
                api.call("DELETE", f"/v1/profiles/{old}")
                log(f"deleted previous store-managed profile {old}")
            except AscError as e:
                log(f"could not delete previous profile {old}: {e}")
        return len(ids)
    except Exception as e:
        db.rollback()
        st = get_state(db)
        st.last_error = str(e)[:1000]
        db.commit()
        raise
    finally:
        api.close()


def generate_certificate(db, log):
    """Create an Apple Distribution certificate and store it as a password-protected .p12."""
    require_enabled()
    password = settings.p12_password
    if not password:
        raise AscError("P12_PASSWORD must be set to protect the generated .p12")
    api = Api()
    try:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        csr = (x509.CertificateSigningRequestBuilder()
               .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ipa-store")]))
               .sign(key, hashes.SHA256()))
        data = api.call("POST", "/v1/certificates", json={"data": {"type": "certificates", "attributes": {
            "csrContent": csr.public_bytes(serialization.Encoding.PEM).decode(),
            "certificateType": "DISTRIBUTION"}}})["data"]
        cert = x509.load_der_x509_certificate(base64.b64decode(data["attributes"]["certificateContent"]))
        p12 = pkcs12.serialize_key_and_certificates(
            b"ipa-store distribution", key, cert, None,
            serialization.BestAvailableEncryption(password.encode()))
        _write_private(P12_FILE, p12)
        st = get_state(db)
        st.cert_id = data["id"]
        st.cert_serial = data["attributes"].get("serialNumber")
        st.cert_expires_at = _ts(data["attributes"].get("expirationDate"))
        db.commit()
        log(f"created distribution certificate {data['id']} (serial {st.cert_serial}, "
            f"expires {data['attributes'].get('expirationDate')})")
    finally:
        api.close()


def status(db) -> dict:
    from .. import schemas
    st = db.get(m.AppleState, 1) or m.AppleState(id=1)
    managed_p12 = settings.asc_enabled and os.path.exists(managed_path(P12_FILE))
    managed_prov = settings.asc_enabled and os.path.exists(managed_path(PROFILE_FILE))
    issues = config_issues()
    return {
        "enabled": settings.asc_enabled,
        "auto_sync": settings.asc_enabled and settings.asc_auto_sync,
        "configured": settings.asc_enabled and not [i for i in issues if not i.startswith("P12_PASSWORD")],
        "issues": issues,
        "certificate": {"id": settings.asc_certificate_id or st.cert_id, "serial": st.cert_serial,
                        "expires_at": schemas.iso(st.cert_expires_at), "managed": managed_p12,
                        "p12_present": p12_available()},
        "profile": {"id": st.profile_id, "name": st.profile_name,
                    "expires_at": schemas.iso(st.profile_expires_at),
                    "device_count": st.profile_device_count, "managed": managed_prov},
        "last_sync_at": schemas.iso(st.last_sync_at),
        "last_error": st.last_error,
    }
