"""App sign-in: PKCE code exchange, bearer tokens and their limits (docs/api-contract.md › App sign-in)."""
import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from app import auth, db as dbm, models as m
from conftest import H, login, make_ipa

VERIFIER = "v" * 43
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
STATE = "app-state-0123456789"
INVALID = {"detail": "invalid or expired code"}


def start(client, **params):
    return client.get("/auth/app/login", params={"code_challenge": CHALLENGE, "state": STATE, **params})


def app_params(response) -> dict:
    assert response.status_code == 302
    u = urlsplit(response.headers["location"])
    assert (u.scheme, u.netloc, u.path) == ("ipa-store", "auth", "")
    return {k: v[0] for k, v in parse_qs(u.query).items()}


def redeem(client, code, verifier=VERIFIER):
    return client.post("/auth/app/token", json={"code": code, "code_verifier": verifier})


def app_login(client, email="u@example.com", admin=0) -> dict:
    r = redeem(client, app_params(start(client, email=email, admin=admin))["code"])
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    return r.json()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def age_tokens(model=m.AppToken, **delta):
    db = dbm.SessionLocal()
    for row in db.scalars(select(model)):
        row.created_at -= timedelta(**delta)
    db.commit()
    db.close()


def test_code_exchange_gives_a_working_token(client):
    params = app_params(start(client))
    assert params["state"] == STATE
    issued = redeem(client, params["code"]).json()
    assert issued["admin_expires_at"] is None and issued["expires_at"].endswith("Z")
    assert not client.cookies  # the browser gets no store session
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=bearer(issued["token"])).json()["email"] == "dev@example.com"
    assert client.get("/api/apps", headers=bearer(issued["token"])).status_code == 200


def test_code_works_once(client):
    code = app_params(start(client))["code"]
    assert redeem(client, code).status_code == 200
    r = redeem(client, code)
    assert r.status_code == 400 and r.json() == INVALID


def test_wrong_verifier_uses_up_the_code(client):
    code = app_params(start(client))["code"]
    assert redeem(client, code, "w" * 43).json() == INVALID
    assert redeem(client, code).status_code == 400


def test_code_expires(client):
    code = app_params(start(client))["code"]
    age_tokens(m.AppLoginCode, seconds=121)
    assert redeem(client, code).status_code == 400


@pytest.mark.parametrize("params", [{"code_challenge": "short"}, {"code_challenge": ""}, {"state": "x"},
                                    {"state": "a" * 20 + "&x=1"}, {"state": STATE + "\n"}])
def test_malformed_login_is_refused(client, params):
    assert start(client, **params).status_code == 400


def test_secrets_are_not_stored_in_clear(client):
    token = app_login(client)["token"]
    start(client)
    db = dbm.SessionLocal()
    assert db.scalar(select(m.AppToken.token_hash)) != token
    assert len(db.scalar(select(m.AppLoginCode.code_hash))) == 64
    db.close()


def test_authorization_header_is_judged_alone(client):
    token = app_login(client)["token"]
    login(client)
    assert client.get("/api/me").status_code == 200
    for value in ("Bearer nope", "Bearer ", "Basic dTpw", token):
        assert client.get("/api/me", headers={"Authorization": value}).status_code == 401


def test_changes_still_need_the_csrf_header(client):
    token = app_login(client)["token"]
    body = {"kind": "other", "text": "something is wrong"}
    assert client.post("/api/apps/1/reports", json=body, headers=bearer(token)).status_code == 403
    assert client.post("/api/apps/1/reports", json=body, headers=bearer(token) | H).status_code == 404


def test_token_lifetime_and_setting_change(client, monkeypatch):
    token = app_login(client)["token"]
    age_tokens(days=29)
    assert client.get("/api/me", headers=bearer(token)).status_code == 200
    monkeypatch.setenv("APP_TOKEN_MAX_AGE", "86400")
    assert client.get("/api/me", headers=bearer(token)).status_code == 401
    monkeypatch.delenv("APP_TOKEN_MAX_AGE")
    age_tokens(days=1)
    assert client.get("/api/me", headers=bearer(token)).status_code == 401


def test_admin_access_lasts_as_long_as_a_web_login(client):
    issued = app_login(client, "admin@example.com", 1)
    assert issued["admin_expires_at"] < issued["expires_at"]
    h = bearer(issued["token"])
    assert client.get("/api/admin/devices", headers=h).status_code == 200
    assert client.post("/api/admin/apps/upload", files={"file": ("a.ipa", make_ipa())}, headers=h | H).status_code == 201
    age_tokens(hours=12)
    r = client.get("/api/admin/devices", headers=h)
    assert r.status_code == 403 and r.json() == {"detail": "admin sign-in expired"}
    assert client.get("/api/me", headers=h).status_code == 200
    # the web login of the same admin is not affected
    login(client, "admin@example.com", True)
    assert client.get("/api/admin/devices").status_code == 200


def test_non_admin_token_has_no_admin_access(client):
    r = client.get("/api/admin/devices", headers=bearer(app_login(client)["token"]))
    assert r.status_code == 403 and r.json() == {"detail": "admin required"}


def test_logout_ends_only_that_token(client):
    one, two = app_login(client)["token"], app_login(client)["token"]
    assert client.post("/auth/app/logout", headers=bearer(one)).status_code == 403
    assert client.post("/auth/app/logout", headers=bearer(one) | H).status_code == 204
    assert client.post("/auth/app/logout", headers=bearer(one) | H).status_code == 204
    assert client.get("/api/me", headers=bearer(one)).status_code == 401
    assert client.get("/api/me", headers=bearer(two)).status_code == 200


def test_oldest_sign_in_is_dropped_beyond_ten(client):
    other = app_login(client, "other@example.com")["token"]
    tokens = [app_login(client)["token"] for _ in range(11)]
    codes = [client.get("/api/me", headers=bearer(t)).status_code for t in tokens]
    assert codes == [401] + [200] * 10
    assert client.get("/api/me", headers=bearer(other)).status_code == 200


def test_new_session_secret_signs_apps_out(client, monkeypatch):
    token = app_login(client)["token"]
    monkeypatch.setenv("SESSION_SECRET", "rotated")
    assert client.get("/api/me", headers=bearer(token)).status_code == 401


def test_enrollment_does_not_take_app_tokens(client):
    r = client.get("/register/profile", headers=bearer(app_login(client)["token"]))
    assert r.status_code == 302


def test_config_and_login_without_any_provider(client, monkeypatch):
    assert client.get("/auth/app/config").json() == {"login": True}
    monkeypatch.setenv("ALLOW_DEV_LOGIN", "0")
    assert client.get("/auth/app/config").json() == {"login": False}
    assert start(client).status_code == 503


# ------------------------------------------------------------------ through the IdP (real Authlib, mocked HTTP)

@pytest.fixture
def idp(client, monkeypatch):
    """Authlib's own client with the network replaced, so the state and PKCE handling under test are the real ones."""
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("OIDC_CLIENT_ID", "ipa-store")
    monkeypatch.setenv("OIDC_CLIENT_SECRET", "s")
    monkeypatch.setattr(auth, "_oauth", None)
    c = auth.get_client()
    fail = {"on": False}

    async def metadata():
        return {"issuer": "https://idp.example.com", "authorization_endpoint": "https://idp.example.com/authorize",
                "token_endpoint": "https://idp.example.com/token"}

    async def fetch(**kw):
        if fail["on"]:
            raise httpx.ConnectError("down")
        return {"access_token": "x"}

    async def userinfo(token=None, **kw):
        return {"sub": "alice", "name": "Alice", "email": "a@example.com", "email_verified": True,
                "groups": ["ipa-store-admins"]}

    monkeypatch.setattr(c, "load_server_metadata", metadata)
    monkeypatch.setattr(c, "fetch_access_token", fetch)
    monkeypatch.setattr(c, "userinfo", userinfo)
    yield fail
    monkeypatch.setattr(auth, "_oauth", None)


def to_idp(response) -> str:
    assert response.status_code == 302
    u = urlsplit(response.headers["location"])
    assert (u.netloc, u.path) == ("idp.example.com", "/authorize")
    q = parse_qs(u.query)
    assert q["redirect_uri"] == ["https://store.example.com/auth/callback"]
    return q["state"][0]


def test_oidc_login_returns_to_the_app(client, idp):
    state = to_idp(start(client, email="mallory@example.com", admin=1))
    params = app_params(client.get("/auth/callback", params={"code": "c", "state": state}))
    assert params["state"] == STATE
    assert client.get("/api/me").status_code == 401  # no web session was started
    me = client.get("/api/me", headers=bearer(redeem(client, params["code"]).json()["token"])).json()
    assert (me["email"], me["is_admin"]) == ("a@example.com", True)


def test_oidc_failure_returns_to_the_app(client, idp):
    state = to_idp(start(client))
    idp["on"] = True
    assert app_params(client.get("/auth/callback", params={"code": "c", "state": state})) == {
        "error": "login_failed", "state": STATE}


def test_web_and_app_login_at_the_same_time(client, idp):
    app_state = to_idp(start(client))
    web_state = to_idp(client.get("/auth/login", params={"next": "/register"}))
    r = client.get("/auth/callback", params={"code": "c", "state": web_state})
    assert r.headers["location"] == "/register" and client.get("/api/me").status_code == 200
    # the web login replaced the browser session, so the app login has to start again: refused, never mixed up
    r = client.get("/auth/callback", params={"code": "c", "state": app_state})
    assert r.status_code == 400


def test_app_login_keeps_the_web_session(client, idp):
    web = to_idp(client.get("/auth/login"))
    client.get("/auth/callback", params={"code": "c", "state": web})
    state = to_idp(start(client))
    assert "code" in app_params(client.get("/auth/callback", params={"code": "c", "state": state}))
    assert client.get("/api/me").status_code == 200
