"""Admin users list, admin apps with versions, GitHub release sources, start-up column migration."""
import plistlib
import sqlite3

import httpx
import pytest
from sqlalchemy import create_engine, inspect

from app import db as dbm, models as m
from app.services import github, jobs, source_sync, versions as vsort
from conftest import H, login, make_ipa, fake_udid_body

GH_HOSTS = "example.com,cdn.example.com,api.github.com,github.com,objects.githubusercontent.com"


def release(tag, assets=("App.ipa",), draft=False, pre=False, body="notes", published="2026-12-01T10:00:00Z"):
    return {"tag_name": tag, "draft": draft, "prerelease": pre, "body": body, "published_at": published,
            "assets": [{"name": a, "size": 1000, "browser_download_url":
                        f"https://github.com/o/r/releases/download/{tag}/{a}"} for a in assets]}


class GitHub:
    def __init__(self):
        self.releases = [release("v1.10.0"), release("v1.9.0", assets=("App.ipa", "App-debug.ipa")),
                         release("v2.0.0-beta", pre=True), release("v3.0.0", draft=True),
                         release("v1.8.0", assets=("source.zip",))]
        self.etag = '"gh1"'
        self.ipa = make_ipa("com.example.ghapp", "1.10.0", "110", "GH App")
        self.requests: list[httpx.Request] = []
        self.status = 200

    def handler(self, request: httpx.Request):
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "api.github.com" and path == "/repos/o/r/releases":
            if self.status != 200:
                return httpx.Response(self.status, headers={"x-ratelimit-remaining": "0"})
            if request.headers.get("if-none-match") == self.etag:
                return httpx.Response(304)
            return httpx.Response(200, json=self.releases, headers={"ETag": self.etag})
        if host == "api.github.com":
            return httpx.Response(404, json={"message": "Not Found"})
        if host == "github.com" and path.startswith("/o/r/releases/download/"):
            return httpx.Response(302, headers={"Location": "https://objects.githubusercontent.com/blob/1"})
        if host == "objects.githubusercontent.com":
            return httpx.Response(200, content=self.ipa)
        return httpx.Response(404)


@pytest.fixture
def gh(monkeypatch):
    monkeypatch.setenv("SOURCE_ALLOWED_HOSTS", GH_HOSTS)
    g = GitHub()
    monkeypatch.setattr(source_sync, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(g.handler)))
    return g


def add_gh(c, url="o/r", **kw):
    return c.post("/api/admin/sources", json={"kind": "github", "url": url, **kw}, headers=H)


# ---------------- users ----------------

def test_users_requires_admin(user_client):
    assert user_client.get("/api/admin/users").status_code == 403


def test_users_list_with_device_counts(client):
    login(client, "bob@example.com")
    prof = client.get("/register/profile")
    tok = plistlib.loads(prof.content)["PayloadContent"]["Challenge"]
    assert client.post(f"/register/udid?token={tok}", content=fake_udid_body()).status_code == 301
    login(client, "admin@example.com", True)
    users = {u["email"]: u for u in client.get("/api/admin/users").json()}
    assert users["bob@example.com"]["devices"] == {"pending": 1, "approved": 0, "rejected": 0, "disabled": 0}
    assert users["admin@example.com"]["is_admin"] is True
    assert users["admin@example.com"]["last_login_at"]


# ---------------- version ordering ----------------

class V:
    def __init__(self, version, build="", id=0, sha256="x"):
        self.version, self.build_version, self.id, self.sha256 = version, build, id, sha256


def test_version_ordering_numeric():
    vs = [V("2.9.3", id=1), V("2.10.0", id=2), V("2.8.0", id=3), V("5.1.9", id=4), V("10.0", id=5)]
    assert [v.version for v in vsort.newest_first(vs)] == ["10.0", "5.1.9", "2.10.0", "2.9.3", "2.8.0"]
    assert [v.build_version for v in vsort.newest_first([V("1.0", "9"), V("1.0", "10")])] == ["10", "9"]
    # a release not downloaded yet has no build number, and is new
    assert [v.id for v in vsort.newest_first([V("1.0", "9", 1), V("1.0", "", 2, None), V("0.9", "", 3, None), V("1.0", "", 4)])] == [2, 1, 4, 3]


# ---------------- admin apps ----------------

def test_admin_apps_newest_first_with_notes(admin_client, monkeypatch):
    doc = {"apps": [{"bundleIdentifier": "com.example.app", "name": "Demo", "versions": [
        {"version": "2.9.3", "downloadURL": "https://cdn.example.com/a.ipa", "localizedDescription": "old",
         "date": "2026-11-01"},
        {"version": "2.10.0", "downloadURL": "https://cdn.example.com/b.ipa", "localizedDescription": "new things",
         "date": "2026-12-20T08:00:00Z"}]}]}
    monkeypatch.setattr(source_sync, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json=doc) if r.url.path == "/source.json" else httpx.Response(404))))
    sid = admin_client.post("/api/admin/sources", json={"name": "S", "url": "https://example.com/source.json"},
                            headers=H).json()["id"]
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["new_versions"] == 2
    apps = admin_client.get("/api/admin/apps").json()
    assert len(apps) == 1 and apps[0]["source_ids"] == [sid] and apps[0]["icon_url"] is None
    vs = apps[0]["versions"]
    assert [v["version"] for v in vs] == ["2.10.0", "2.9.3"]
    assert vs[0]["notes"] == "new things" and vs[0]["released_at"] == "2026-12-20T08:00:00Z"
    assert vs[1]["released_at"] == "2026-11-01T00:00:00Z"
    assert admin_client.get(f"/api/admin/apps/{apps[0]['id']}/icon").status_code == 404


def test_admin_apps_requires_admin(user_client):
    assert user_client.get("/api/admin/apps").status_code == 403
    assert user_client.get("/api/admin/apps/1/icon").status_code == 403


# ---------------- GitHub sources ----------------

@pytest.mark.parametrize("spec", ["o/r", "github.com/o/r", "https://github.com/o/r", "https://github.com/o/r.git",
                                  "https://www.github.com/o/r/releases/tag/v1", " o/r/ "])
def test_parse_repo_accepts(spec):
    assert github.parse_repo(spec) == ("o", "r")


@pytest.mark.parametrize("spec", ["", "o", "https://gitlab.com/o/r", "o/..", "o r/x", "https://github.com/o"])
def test_parse_repo_rejects(spec):
    with pytest.raises(github.BadRepo):
        github.parse_repo(spec)


def test_github_source_needs_api_host_allowed(admin_client):
    r = add_gh(admin_client)  # default allowlist has no api.github.com
    assert r.status_code == 400 and "api.github.com" in r.json()["detail"]


def test_github_source_add_canonical_and_duplicate(admin_client, gh):
    r = add_gh(admin_client, "https://github.com/o/r.git", asset_pattern="App.ipa")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["url"] == "https://github.com/o/r" and s["name"] == "o/r" and s["kind"] == "github"
    assert s["asset_pattern"] == "App.ipa" and s["include_prereleases"] is False and s["app_id"] is None
    assert add_gh(admin_client, "o/r").status_code == 409
    assert add_gh(admin_client, "not a repo").status_code == 400
    alt = admin_client.get("/api/admin/sources").json()
    assert all(x["kind"] == "github" for x in alt)


def test_github_preview(admin_client, gh):
    r = admin_client.post("/api/admin/sources/github/preview", json={"url": "o/r"}, headers=H)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["repo"] == "o/r" and p["releases"] == 4 and p["matching"] == 2
    assert [i["tag"] for i in p["items"]] == ["v1.10.0", "v1.9.0"] and p["items"][0]["version"] == "1.10.0"
    pre = admin_client.post("/api/admin/sources/github/preview", json={"url": "o/r", "include_prereleases": True},
                            headers=H).json()
    assert [i["tag"] for i in pre["items"]] == ["v1.10.0", "v1.9.0", "v2.0.0-beta"]
    assert admin_client.post("/api/admin/sources/github/preview", json={"url": "o/missing"},
                             headers=H).status_code == 404
    assert admin_client.post("/api/admin/sources/github/preview", json={"url": "o/r"}).status_code == 403  # CSRF
    gh.status = 403
    r = admin_client.post("/api/admin/sources/github/preview", json={"url": "o/r"}, headers=H)
    assert r.status_code == 502 and "rate limit" in r.json()["detail"]


def test_github_sync_sign_adopts_bundle_id(admin_client, gh):
    sid = add_gh(admin_client).json()["id"]
    r = admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    assert r.json() == {"new_versions": 2, "not_modified": False, "auto_sign_jobs": []}
    src = admin_client.get("/api/admin/sources").json()[0]
    assert src["app_id"] and src["etag"] == '"gh1"' and src["last_status"].startswith("ok")
    apps = admin_client.get("/api/admin/apps").json()
    assert len(apps) == 1 and apps[0]["bundle_id"] == "github:o/r" and apps[0]["name"] == "r"
    vs = apps[0]["versions"]
    assert [v["version"] for v in vs] == ["1.10.0", "1.9.0"]
    assert vs[0]["notes"] == "notes" and vs[0]["released_at"] == "2026-12-01T10:00:00Z" and vs[0]["size"] == 1000
    assert vs[1]["download_url"].endswith("/v1.9.0/App.ipa")  # first matching asset only
    # unchanged → 304
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["not_modified"] is True
    # changed but nothing new → no duplicates
    gh.etag = '"gh2"'
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["new_versions"] == 0

    r = admin_client.post(f"/api/admin/versions/{vs[0]['id']}/sign", headers=H)
    assert r.status_code == 202 and jobs.wait_all(20)
    job = admin_client.get(f"/api/admin/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "succeeded", job
    app = admin_client.get("/api/admin/apps").json()[0]
    assert app["bundle_id"] == "com.example.ghapp" and app["name"] == "GH App"
    assert app["versions"][0]["build_version"] == "110" and app["versions"][0]["status"] == "signed"
    # the download went github.com → objects.githubusercontent.com
    assert [r.url.host for r in gh.requests][-2:] == ["github.com", "objects.githubusercontent.com"]


def test_github_merge_into_existing_app(admin_client, gh):
    up = admin_client.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa("com.example.ghapp", "1.0", "1"))},
                           headers=H)
    assert up.status_code == 201
    existing = up.json()["app_id"]
    sid = add_gh(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = [a for a in admin_client.get("/api/admin/apps").json() if a["bundle_id"] == "github:o/r"][0]["versions"][0]["id"]
    admin_client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert jobs.wait_all(20)
    apps = admin_client.get("/api/admin/apps").json()
    assert [a["id"] for a in apps] == [existing]
    assert sorted(v["version"] for v in apps[0]["versions"]) == ["1.0", "1.10.0", "1.9.0"]
    assert apps[0]["source_ids"] == [sid]  # the upload moved to the source, still marked
    assert [v["version"] for v in apps[0]["versions"] if v["uploaded"]] == ["1.0"]
    assert admin_client.get("/api/admin/sources").json()[0]["app_id"] == existing
    # later syncs keep using the merged app
    gh.etag = '"gh3"'
    gh.releases.insert(0, release("v1.11.0"))
    assert admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H).json()["new_versions"] == 1
    assert len(admin_client.get("/api/admin/apps").json()) == 1


def test_github_token_only_sent_to_api_host(admin_client, gh, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    sid = add_gh(admin_client).json()["id"]
    admin_client.post(f"/api/admin/sources/{sid}/sync", headers=H)
    vid = admin_client.get("/api/admin/apps").json()[0]["versions"][0]["id"]
    admin_client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert jobs.wait_all(20)
    api_reqs = [r for r in gh.requests if r.url.host == "api.github.com"]
    assert api_reqs and all(r.headers.get("authorization") == "Bearer ghp_secret" for r in api_reqs)
    assert all("authorization" not in r.headers for r in gh.requests if r.url.host != "api.github.com")
    job = admin_client.get("/api/admin/jobs").json()[0]
    assert "ghp_secret" not in (job["log"] or "") and "ghp_secret" not in str(admin_client.get("/api/admin/sources").json())


def test_open_stream_drops_authorization_on_cross_host_redirect(env):
    seen = []

    def h(req):
        seen.append(req)
        if req.url.host == "example.com":
            return httpx.Response(302, headers={"Location": "https://cdn.example.com/x"})
        return httpx.Response(200, content=b"ok")
    with httpx.Client(transport=httpx.MockTransport(h)) as c, \
            source_sync.open_stream(c, "https://example.com/a", {"Authorization": "Bearer t", "Accept": "x"}) as r:
        assert r.status_code == 200
    assert seen[0].headers["authorization"] == "Bearer t"
    assert "authorization" not in seen[1].headers and seen[1].headers["accept"] == "x"


def test_seed_github_source(env, gh, tmp_path, monkeypatch):
    cfg = tmp_path / "sources.json"
    cfg.write_text('[{"name": "GH", "url": "https://github.com/o/r", "kind": "github", "include_prereleases": true},'
                   ' {"name": "bad", "url": "x", "kind": "nope"}]')
    monkeypatch.setenv("SOURCES_CONFIG", str(cfg))
    from app.main import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(), base_url="https://store.example.com"):
        pass
    db = dbm.SessionLocal()
    try:
        srcs = db.query(m.Source).all()
        assert [(s.name, s.kind, s.include_prereleases, s.asset_pattern) for s in srcs] == [("GH", "github", True, "*.ipa")]
    finally:
        db.close()


# ---------------- start-up migration ----------------

def test_add_missing_columns_upgrades_old_schema(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, name VARCHAR(255) NOT NULL, url TEXT NOT NULL UNIQUE,"
                " etag VARCHAR(255), body_sha256 VARCHAR(64), last_synced_at DATETIME, last_status TEXT)")
    con.execute("INSERT INTO sources (name, url) VALUES ('old', 'https://example.com/s.json')")
    con.commit()
    con.close()
    eng = create_engine(f"sqlite:///{path}")
    m.Base.metadata.create_all(eng)
    dbm.add_missing_columns(eng, m.Base.metadata)
    cols = {c["name"] for c in inspect(eng).get_columns("sources")}
    assert {"kind", "asset_pattern", "include_prereleases", "app_id"} <= cols
    dbm.add_missing_columns(eng, m.Base.metadata)  # idempotent
    with eng.connect() as c:
        assert c.exec_driver_sql("SELECT name, kind FROM sources").fetchall() == [("old", None)]
    eng.dispose()


def test_new_admin_routes_require_session(client):
    for path in ("/api/admin/users", "/api/admin/apps", "/api/admin/apps/1/icon"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/admin/sources/github/preview", json={"url": "o/r"}, headers=H).status_code == 401
