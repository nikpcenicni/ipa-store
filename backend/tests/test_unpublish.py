"""Withdrawing published versions (docs/api-contract.md › Admin API)."""
import os

from app import db as dbm, models as m
from app.services import jobs, signer
from conftest import H, give_approved_device, login, make_ipa


def publish(c, version):
    login(c, "admin@example.com", True)
    v = c.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa(version=version, build=version))}, headers=H).json()
    sign_and_publish(c, v["id"])
    return v


def sign_and_publish(c, vid):
    assert c.post(f"/api/admin/versions/{vid}/sign", headers=H).status_code == 202
    assert jobs.wait_all(10)
    assert c.post(f"/api/admin/versions/{vid}/publish", headers=H).status_code == 200


def unpublish(c, vid):
    return c.post(f"/api/admin/versions/{vid}/unpublish", headers=H)


def link(c, app_id):
    r = c.post(f"/api/apps/{app_id}/install-link", headers=H)
    return r.json()["manifest_url"] if r.status_code == 200 else r.status_code


def test_old_version(client):
    v1 = publish(client, "1.0")
    login(client)
    give_approved_device("u@example.com")
    old = link(client, v1["app_id"])
    v2 = publish(client, "1.1")
    assert client.get(old).status_code == 200  # a link from before still installs the old version
    r = unpublish(client, v1["id"])
    assert r.status_code == 200 and r.json()["status"] == "unpublished"
    assert client.get(old).status_code == 404 and not os.path.exists(signer.signed_path(v1["id"]))
    app = client.get(f"/api/apps/{v1['app_id']}").json()
    assert app["published_version"]["id"] == v2["id"]
    entry = client.get("/api/admin/audit", params={"action": "version.unpublish"}).json()["items"][0]
    assert entry["target"] == str(v1["id"]) and "was superseded" in entry["detail"]


def test_live_version_leaves_the_store_and_can_come_back(client):
    v = publish(client, "1.0")
    login(client)
    give_approved_device("u@example.com")
    url = link(client, v["app_id"])
    login(client, "admin@example.com", True)
    assert unpublish(client, v["id"]).status_code == 200
    assert client.get("/api/apps").json() == [] and client.get(url).status_code == 404
    assert client.get("/api/admin/apps").json()[0]["versions"][0]["status"] == "unpublished"
    # re-signing everything leaves it alone
    client.post("/api/admin/resign-all", headers=H)
    assert jobs.wait_all(10) and not os.path.exists(signer.signed_path(v["id"]))
    sign_and_publish(client, v["id"])
    login(client)
    assert client.get(link(client, v["app_id"])).status_code == 200


def test_back_to_an_older_version(client):
    v1, v2 = publish(client, "1.0"), publish(client, "1.1")
    unpublish(client, v1["id"])
    sign_and_publish(client, v1["id"])
    status = {v["version"]: v["status"] for v in client.get("/api/admin/apps").json()[0]["versions"]}
    assert status == {"1.0": "published", "1.1": "superseded"} and v2


def test_refused(client):
    v = publish(client, "1.0")
    assert unpublish(client, 999).status_code == 404
    db = dbm.SessionLocal()
    for kind, target in (("resign_all", None), ("sign", v["id"])):
        job = m.SignJob(kind=kind, status="queued", target_version_id=target)
        db.add(job)
        db.commit()
        assert unpublish(client, v["id"]).status_code == 409
        db.delete(job)
        db.commit()
    db.close()
    assert client.post(f"/api/admin/versions/{v['id']}/unpublish").status_code == 403
    assert unpublish(client, v["id"]).status_code == 200
    assert unpublish(client, v["id"]).status_code == 409
    login(client)
    assert unpublish(client, v["id"]).status_code == 403
