"""Renaming devices, and showing the iOS version for the build the device reported."""
import json
import os

import httpx
import pytest

from app.services import ios_builds, source_sync
from conftest import H, login
from test_device_links import enroll, devices

U1 = "00008110-000A1B2C3D4E5F70"


@pytest.fixture(autouse=True)
def fresh_table(monkeypatch):
    monkeypatch.setattr(ios_builds, "_downloaded", None)
    yield
    ios_builds.stop_scheduler()


def my_devices(client):
    return client.get("/api/devices/mine").json()


def test_bundled_table_maps_builds_to_versions():
    assert ios_builds.version_for("22C152") == "18.2"
    assert ios_builds.version_for(" 22A3354 ") == "18.0"
    assert ios_builds.version_for("99Z999") is None
    assert ios_builds.version_for("") is None and ios_builds.version_for(None) is None


def test_device_out_has_ios_version(client):
    enroll(client, "alice@example.com", U1)
    d = my_devices(client)[0]
    assert d["os_version"] == "17.4.1" and d["ios_version"] == "17.4.1"  # the fake payload reports a version
    from app import db as dbm, models as m
    db = dbm.SessionLocal()
    db.query(m.Device).update({"os_version": "22C152"})
    db.commit()
    db.close()
    d = my_devices(client)[0]
    assert d["os_version"] == "22C152" and d["ios_version"] == "18.2"


def test_user_renames_own_device_only(client):
    enroll(client, "alice@example.com", U1)
    did = my_devices(client)[0]["id"]
    r = client.patch(f"/api/devices/{did}", headers=H, json={"name": "  Alice's\tiPhone  15 "})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Alice's iPhone 15"
    assert my_devices(client)[0]["name"] == "Alice's iPhone 15"
    for bad in ("", "   ", "x" * 51):
        assert client.patch(f"/api/devices/{did}", headers=H, json={"name": bad}).status_code == 400
    assert client.patch(f"/api/devices/{did}", json={"name": "no csrf"}).status_code == 403
    login(client, "mallory@example.com")
    assert client.patch(f"/api/devices/{did}", headers=H, json={"name": "mine now"}).status_code == 404
    assert client.patch("/api/devices/99999", headers=H, json={"name": "x"}).status_code == 404
    assert devices(client)[U1]["name"] == "Alice's iPhone 15"


def test_admin_renames_any_device_and_it_is_audited(client):
    enroll(client, "alice@example.com", U1)
    did = devices(client)[U1]["id"]
    r = client.patch(f"/api/admin/devices/{did}", headers=H, json={"name": "Spare iPad"})
    assert r.status_code == 200 and r.json()["name"] == "Spare iPad" and r.json()["user_email"] == "alice@example.com"
    assert client.patch("/api/admin/devices/99999", headers=H, json={"name": "x"}).status_code == 404
    from app import db as dbm, models as m
    db = dbm.SessionLocal()
    assert db.query(m.AuditLog).filter_by(action="device.rename").count() == 1
    db.close()
    login(client, "alice@example.com")
    assert client.patch(f"/api/admin/devices/{did}", headers=H, json={"name": "x"}).status_code == 403


def serve(monkeypatch, handler):
    monkeypatch.setattr(source_sync, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_refresh_downloads_and_merges_over_bundled(client, monkeypatch, tmp_path):
    monkeypatch.setenv("IOS_BUILDS_URL", "https://tables.example/ios_builds.json")
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", "tables.example")
    serve(monkeypatch, lambda req: httpx.Response(200, json={"99Z999": "99.1", "22C152": "18.2"}))
    assert ios_builds.refresh() == 2
    assert ios_builds.version_for("99Z999") == "99.1"
    assert ios_builds.version_for("22A3354") == "18.0"  # bundled still used
    with open(ios_builds.downloaded_path()) as f:
        assert json.load(f)["99Z999"] == "99.1"
    # a restart reads the stored table
    monkeypatch.setattr(ios_builds, "_downloaded", None)
    assert ios_builds.version_for("99Z999") == "99.1"


def test_refresh_refuses_disallowed_hosts_and_bad_tables(client, monkeypatch):
    monkeypatch.setenv("IOS_BUILDS_URL", "https://tables.example/ios_builds.json")
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", "other.example")
    serve(monkeypatch, lambda req: httpx.Response(200, json={"99Z999": "99.1"}))
    with pytest.raises(source_sync.HostNotAllowed):
        ios_builds.refresh()
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", "tables.example")
    for body in (b"not json", b"[]", b"{}", json.dumps({"99Z999": "<script>"}).encode(),
                 json.dumps({"bad key": "1.0"}).encode(), b"{" + b" " * (ios_builds.MAX_BYTES + 1)):
        serve(monkeypatch, lambda req, body=body: httpx.Response(200, content=body))
        with pytest.raises(ios_builds.TableError):
            ios_builds.refresh()
    serve(monkeypatch, lambda req: httpx.Response(500))
    with pytest.raises(ios_builds.TableError):
        ios_builds.refresh()
    assert not os.path.exists(ios_builds.downloaded_path())
    assert ios_builds.version_for("99Z999") is None


def test_scheduler_only_runs_when_configured(monkeypatch):
    monkeypatch.delenv("IOS_BUILDS_URL", raising=False)
    assert ios_builds.start_scheduler() is False
    monkeypatch.setenv("IOS_BUILDS_URL", "https://tables.example/ios_builds.json")
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", "tables.example")
    serve(monkeypatch, lambda req: httpx.Response(200, json={"99Z999": "99.1"}))
    assert ios_builds.start_scheduler() is True
    assert ios_builds.start_scheduler() is False  # already running
    ios_builds.stop_scheduler()
    ios_builds._thread.join(timeout=5)
    assert not ios_builds._thread.is_alive()
