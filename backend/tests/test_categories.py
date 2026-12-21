"""App categories: from the AltStore source, overridable by an admin."""
from conftest import H, login
from test_app import add_source, remote, seed_published  # noqa: F401  (remote is a fixture)


def _admin_app(c):
    return c.get("/api/admin/apps").json()[0]


def test_source_category_is_stored_and_admin_overrides_it(admin_client, remote):
    remote.doc["apps"][0]["category"] = "Games"
    sid = add_source(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    a = _admin_app(admin_client)
    assert a["category"] == "games" and a["source_category"] == "games" and a["category_override"] is False

    r = admin_client.patch(f"/api/admin/apps/{a['id']}", json={"category": "utilities"}, headers=H)
    assert r.status_code == 200 and r.json()["category"] == "utilities" and r.json()["category_override"] is True
    # a later sync refreshes the source category but keeps the admin's choice
    remote.doc["apps"][0]["category"] = "social"
    remote.etag = '"v2"'
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    a = _admin_app(admin_client)
    assert a["category"] == "utilities" and a["source_category"] == "social"
    # null goes back to the source's category; replaces_app is untouched by a category-only PATCH
    r = admin_client.patch(f"/api/admin/apps/{a['id']}", json={"category": None}, headers=H)
    assert r.json()["category"] == "social" and r.json()["category_override"] is False


def test_unknown_categories_are_ignored_or_rejected(admin_client, remote):
    remote.doc["apps"][0]["category"] = "<script>"
    sid = add_source(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    a = _admin_app(admin_client)
    assert a["category"] is None
    assert admin_client.patch(f"/api/admin/apps/{a['id']}", json={"category": "Games"}, headers=H).status_code == 400
    assert admin_client.patch(f"/api/admin/apps/{a['id']}", json={"category": "weather"}, headers=H).status_code == 400


def test_category_and_replaces_app_patch_independently(client):
    seed_published()
    login(client, "admin@example.com", True)
    app_id = _admin_app(client)["id"]
    client.patch(f"/api/admin/apps/{app_id}", json={"replaces_app": "YouTube"}, headers=H)
    r = client.patch(f"/api/admin/apps/{app_id}", json={"category": "photo-video"}, headers=H).json()
    assert r["replaces_app"] == "YouTube" and r["category"] == "photo-video"
    login(client, "u@example.com")
    assert client.get(f"/api/apps/{app_id}").json()["category"] == "photo-video"
    assert client.get("/api/apps").json()[0]["category"] == "photo-video"
