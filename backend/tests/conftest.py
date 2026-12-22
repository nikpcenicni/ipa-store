import io
import json
import os
import plistlib
import stat
import sys
import tempfile
import zipfile

os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(prefix="ipas-"), "x.db"))

import httpx
import pytest
from fastapi.testclient import TestClient

H = {"X-Requested-With": "ipa-store"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    certs = tmp_path / "certs"
    certs.mkdir()
    (certs / "dist.p12").write_bytes(b"")  # existence only — never read
    (certs / "adhoc.mobileprovision").write_bytes(b"")
    argv_log = tmp_path / "zsign-argv.jsonl"
    fake = tmp_path / "fake-zsign"
    fake.write_text(f"""#!{sys.executable}
import json, os, shutil, sys
a = sys.argv[1:]
open({str(argv_log)!r}, "a").write(json.dumps(a) + "\\n")
# like the store's patched zsign, the password comes in the environment (never as -p)
open({str(tmp_path / "zsign-env.jsonl")!r}, "a").write(json.dumps({{
    "password": os.environ.get("ZSIGN_P12_PASSWORD"), "ents_dir": os.environ.get("ZSIGN_ENTITLEMENTS_DIR")}}) + "\\n")
shutil.copy(a[-1], a[a.index("-o") + 1])
if "-e" in a:
    shutil.copy(a[a.index("-e") + 1], {str(tmp_path / "zsign-entitlements.plist")!r})
d = os.environ.get("ZSIGN_ENTITLEMENTS_DIR")
if d:  # like the store's patched zsign: record the files and log each bundle it used one for
    shutil.copytree(d, {str(tmp_path / "zsign-ents-dir")!r}, dirs_exist_ok=True)
    if not os.path.exists({str(tmp_path / "stock-zsign")!r}):
        for f in sorted(os.listdir(d)):
            print(">>> Entitlements: \t" + f[:-6] + " (per bundle)")
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    vals = {
        "DATABASE_URL": f"sqlite:///{tmp_path}/t.db", "STORAGE_DIR": str(tmp_path / "storage"),
        "SESSION_SECRET": "test-secret", "BASE_URL": "https://store.example.com",
        "ALLOW_DEV_LOGIN": "1", "P12_PATH": str(certs / "dist.p12"), "P12_PASSWORD": "hunter2-secret",
        "PROV_PATH": str(certs / "adhoc.mobileprovision"), "ZSIGN_BIN": str(fake),
        "SOURCE_ALLOWED_HOSTS": "example.com,cdn.example.com",
        "RATE_LIMIT_PER_MINUTE": "0",  # many logins per test; test_ratelimit.py turns it on
    }
    for k in ("GOTIFY_URL", "GOTIFY_TOKEN", "SMTP_HOST", "NOTIFY_EMAIL_TO", "METRICS_TOKEN",
              "DEVICE_LIMIT", "DEVICE_WARN", "SOURCES_CONFIG", "OIDC_ISSUER", "APP_VERSION",
              "SIGNING_TEAM_ID", "SOURCE_ALLOW_HTTP", "SESSION_MAX_AGE", "SMTP_TLS", "SMTP_USER", "OIDC_CLIENT_ID",
              "OIDC_REQUIRE_EMAIL_VERIFIED", "ENROLL_REQUIRE_SIGNATURE", "MDM_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    for k, v in vals.items():
        monkeypatch.setenv(k, v)
    from app import db
    db.reset_engine()
    from app.services import stats
    stats.source_sync.clear()
    stats.installs = 0
    stats.rate_limited.clear()
    yield {"argv_log": argv_log, "tmp": tmp_path}
    from app.services import jobs
    jobs.wait_all(10)
    db.reset_engine()


@pytest.fixture
def client(env):
    from app.main import create_app
    with TestClient(create_app(), base_url="https://store.example.com", follow_redirects=False) as c:
        yield c


def login(client, email="u@example.com", admin=False):
    r = client.get("/auth/dev-login", params={"email": email, "admin": int(admin)})
    assert r.status_code == 302
    return r


@pytest.fixture
def user_client(client):
    login(client)
    return client


@pytest.fixture
def admin_client(client):
    login(client, "admin@example.com", True)
    return client


def make_ipa(bundle_id="com.example.app", version="1.0", build="7", name="Demo", binary_plist=True) -> bytes:
    plist = {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": version,
             "CFBundleVersion": build, "CFBundleDisplayName": name}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Payload/Demo.app/Info.plist",
                   plistlib.dumps(plist, fmt=plistlib.FMT_BINARY if binary_plist else plistlib.FMT_XML))
        z.writestr("Payload/Demo.app/Demo", b"\x00bin")
    return buf.getvalue()


def fake_udid_body(udid="00008030-001234567890002E", name="Alice's iPhone") -> bytes:
    xml = plistlib.dumps({"UDID": udid, "PRODUCT": "iPhone14,5", "VERSION": "17.4.1",
                          "SERIAL": "F2LXXXXXXXXX", "DEVICE_NAME": name, "CHALLENGE": "x"})
    return b"0\x82\x0b\xff\x06\t*\x86H\x86\xf7\r\x01\x07\x02\xa0\x82" + xml + b"\x30\x82\x01\x0a\x00\xff\xfe"


def give_approved_device(email: str, udid: str | None = None, status: str = "approved") -> int:
    """A device owned by the user with this email (who must have logged in). Install links need an approved one."""
    import secrets
    from app import db as dbm, models as m
    db = dbm.SessionLocal()
    try:
        user = db.query(m.User).filter_by(email=email).one()
        d = m.Device(udid=udid or secrets.token_hex(20), name="Test iPhone", status=status, user_id=user.id)
        db.add(d)
        db.commit()
        return d.id
    finally:
        db.close()
