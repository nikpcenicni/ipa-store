"""Install records per registered device (docs/api-contract.md › Installs)."""
import plistlib
from urllib.parse import urlsplit

import pytest

from app import db as dbm, models as m
from app.services import jobs
from conftest import H, login, make_ipa

UA = "com.apple.appstored/1.0 iOS/26.2 model/{} hwp/t8150 build/23C55 (6; dt:349) AMS/1"
PHONE, PAD = "iPhone18,1", "iPad13,4"


def publish(client, version="1.0", build="7") -> tuple[int, int]:
    login(client, "admin@example.com", True)
    v = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa(version=version, build=build))}, headers=H).json()
    client.post(f"/api/admin/versions/{v['id']}/sign", headers=H)
    jobs.wait_all(10)
    assert client.post(f"/api/admin/versions/{v['id']}/publish", headers=H).status_code == 200
    return v["app_id"], v["id"]


def user_with(client, *models, email="u@example.com", status="approved") -> list[int]:
    """Logs in as the user, who owns one device per model; returns the device ids."""
    login(client, email)
    db = dbm.SessionLocal()
    uid = db.query(m.User).filter_by(email=email).one().id
    n = db.query(m.Device).count()
    devices = [m.Device(udid=f"{n + i:040x}", name=f"d{i}", model=mod, status=status, user_id=uid) for i, mod in enumerate(models)]
    db.add_all(devices)
    db.commit()
    ids = [d.id for d in devices]
    db.close()
    return ids


def links(client, app_id, device_id=None) -> tuple[str, str]:
    r = client.post(f"/api/apps/{app_id}/install-link", headers=H, **({"json": {"device_id": device_id}} if device_id else {}))
    assert r.status_code == 200, r.text
    manifest = r.json()["manifest_url"]
    return manifest, plistlib.loads(client.get(manifest).content)["items"][0]["assets"][0]["url"]


def download(client, app_id, device_id=None, ua="x"):
    assert client.get(links(client, app_id, device_id)[1], headers={"User-Agent": ua}).status_code == 200


def installed(client, device_id) -> list:
    r = client.get("/api/installs", params={"device_id": device_id})
    assert r.status_code == 200
    return [(i["app_id"], i["version_id"]) for i in r.json()]


def test_two_devices_of_the_same_model_are_separate(client):
    app_id, vid = publish(client)
    a, b = user_with(client, PHONE, PHONE)
    download(client, app_id, a, UA.format(PHONE))
    assert installed(client, a) == [(app_id, vid)] and installed(client, b) == []
    download(client, app_id, b)
    client.delete(f"/api/installs/{app_id}", params={"device_id": a}, headers=H)
    assert installed(client, a) == [] and installed(client, b) == [(app_id, vid)]


def test_a_link_opened_on_another_device_is_not_recorded(client):
    app_id, _ = publish(client)
    phone, pad = user_with(client, PHONE, PAD)
    download(client, app_id, phone, UA.format(PAD))
    assert installed(client, phone) == [] and installed(client, pad) == []


def test_the_page_learns_the_device_from_what_ios_reports(client):
    app_id, _ = publish(client)
    phone, pad = user_with(client, PHONE, PAD)
    manifest, _ = links(client, app_id)
    token = manifest.split("?t=")[1]
    ask = lambda: client.get("/api/install-device", params={"t": token})
    assert ask().json() == {"device_id": None}  # iOS hasn't fetched the manifest yet
    client.get(manifest, headers={"User-Agent": UA.format(PAD)})
    assert ask().json() == {"device_id": pad}
    assert client.get("/api/install-device", params={"t": token + "x"}).status_code == 404
    login(client, "other@example.com")
    assert ask().status_code == 404


def test_the_page_learns_nothing_when_two_devices_match(client):
    app_id, _ = publish(client)
    user_with(client, PHONE, PHONE)
    manifest, _ = links(client, app_id)
    client.get(manifest, headers={"User-Agent": UA.format(PHONE)})
    assert client.get("/api/install-device", params={"t": manifest.split("?t=")[1]}).json() == {"device_id": None}


def test_only_the_download_counts(client):
    app_id, vid = publish(client)
    d, = user_with(client, PHONE)
    _, ipa = links(client, app_id, d)
    assert client.head(ipa).status_code == 200
    assert installed(client, d) == []
    assert client.get(ipa, headers={"Range": "bytes=0-9"}).status_code == 206
    assert client.get(ipa).status_code == 200  # several requests, one record
    i, = client.get("/api/installs", params={"device_id": d}).json()
    assert (i["app_id"], i["version_id"], i["version"], i["build_version"]) == (app_id, vid, "1.0", "7")
    assert i["signed_at"] and i["installed_at"]


@pytest.mark.parametrize("on_manifest", [True, False])
def test_safari_install_finds_the_device_by_model(client, on_manifest):
    app_id, vid = publish(client)
    phone, pad = user_with(client, PHONE, PAD)
    manifest, ipa = links(client, app_id)
    client.get(manifest, headers={"User-Agent": UA.format(PAD) if on_manifest else "x"})
    client.get(ipa, headers={"User-Agent": "x" if on_manifest else UA.format(PAD)})
    assert installed(client, pad) == [(app_id, vid)] and installed(client, phone) == []


@pytest.mark.parametrize("models,ua,expected", [
    ((PHONE, PHONE), UA.format(PHONE), None),        # two candidates: never guess
    ((PHONE, PAD), "x", None),
    ((PHONE,), "x", 0),                              # their only device
    ((PHONE,), UA.format(PAD), None),                # not one of theirs
    ((PHONE, ""), UA.format(PAD), 1),                # imported device without a model
    ((PHONE, ""), UA.format(PHONE), 0),
    (("", ""), UA.format(PHONE), None),
])
def test_records_only_when_certain(client, models, ua, expected):
    app_id, vid = publish(client)
    ids = user_with(client, *models)
    download(client, app_id, ua=ua)
    assert [installed(client, d) for d in ids] == [[(app_id, vid)] if i == expected else [] for i in range(len(ids))]


def test_newer_version_replaces_the_record(client):
    app_id, v1 = publish(client)
    d, = user_with(client, PHONE)
    download(client, app_id, d)
    _, v2 = publish(client, "1.1")
    login(client)
    assert installed(client, d) == [(app_id, v1)]
    download(client, app_id, d)
    assert installed(client, d) == [(app_id, v2)]


def test_marking_by_hand(client):
    app_id, v1 = publish(client)
    publish(client, "1.1")
    unreleased = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa(version="2.0"))}, headers=H).json()["id"]
    d, = user_with(client, PHONE)
    url = f"/api/installs/{app_id}"
    assert client.put(url, json={"device_id": d, "version_id": v1}, headers=H).json()["version"] == "1.0"
    r = client.put(url, json={"device_id": d}, headers=H)
    assert r.status_code == 200 and r.json()["version_id"] is None and r.json()["version"] is None
    assert installed(client, d) == [(app_id, None)]
    for _ in range(2):
        assert client.delete(url, params={"device_id": d}, headers=H).status_code == 204
    assert installed(client, d) == []
    for vid in (999, unreleased):
        assert client.put(url, json={"device_id": d, "version_id": vid}, headers=H).status_code == 404
    assert client.put("/api/installs/999", json={"device_id": d}, headers=H).status_code == 404


def test_only_your_own_devices(client):
    app_id, _ = publish(client)
    theirs, = user_with(client, PHONE, email="other@example.com")
    mine, = user_with(client, PHONE)
    assert client.get("/api/installs", params={"device_id": theirs}).status_code == 404
    assert client.put(f"/api/installs/{app_id}", json={"device_id": theirs}, headers=H).status_code == 404
    assert client.delete(f"/api/installs/{app_id}", params={"device_id": theirs}, headers=H).status_code == 404
    assert client.post(f"/api/apps/{app_id}/install-link", json={"device_id": theirs}, headers=H).status_code == 404
    assert client.put(f"/api/installs/{app_id}", json={"device_id": mine}).status_code == 403
    assert client.delete(f"/api/installs/{app_id}", params={"device_id": mine}).status_code == 403
    client.cookies.clear()
    assert client.get("/api/installs", params={"device_id": mine}).status_code == 401


def test_links_opened_on_two_devices_at_the_same_moment(client, monkeypatch):
    from app.services import install_tokens
    now = install_tokens.time.time()
    monkeypatch.setattr(install_tokens.time, "time", lambda: now)
    app_id, vid = publish(client)
    phone, pad = user_with(client, PHONE, PAD)
    on_phone, on_pad = links(client, app_id), links(client, app_id)
    assert on_phone != on_pad
    client.get(on_phone[0], headers={"User-Agent": UA.format(PHONE)})
    client.get(on_pad[0], headers={"User-Agent": UA.format(PAD)})
    client.get(on_phone[1], headers={"User-Agent": "x"})
    assert installed(client, phone) == [(app_id, vid)] and installed(client, pad) == []


def test_a_changed_token_is_refused(client):
    app_id, _ = publish(client)
    a, b = user_with(client, PHONE, PHONE)
    u = urlsplit(links(client, app_id, a)[1])
    app, ver, exp, user, device, nonce, sig = u.query.removeprefix("t=").split(".")
    assert device == str(a)
    assert client.get(f"{u.path}?t={app}.{ver}.{exp}.{user}.{b}.{nonce}.{sig}").status_code == 403
    assert client.get(f"{u.path}?t={app}.{ver}.{exp}.{int(user) + 1}.{device}.{nonce}.{sig}").status_code == 403
