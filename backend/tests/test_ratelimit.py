import pytest
from conftest import H, login, fake_udid_body


@pytest.fixture
def limited(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    return client


def test_rate_limit_auth_paths(limited):
    for _ in range(3):
        assert limited.get("/auth/dev-login", params={"email": "a@example.com"}).status_code == 302
    r = limited.get("/auth/dev-login", params={"email": "a@example.com"})
    assert r.status_code == 429
    assert r.json() == {"detail": "too many requests"}
    assert 1 <= int(r.headers["retry-after"]) <= 60
    assert limited.post("/auth/logout", headers=H).status_code == 429
    assert limited.get("/auth/login").status_code == 429
    # other paths are not limited
    assert limited.get("/healthz").status_code == 200
    assert limited.get("/api/me").status_code == 200  # still logged in from the allowed dev-logins
    text = limited.get("/metrics").text
    assert 'ipa_store_rate_limited_total{route="auth"} 3.0' in text


def test_rate_limit_register_paths_share_the_budget(limited):
    login(limited)
    login(limited)
    assert limited.get("/register/profile").status_code == 200
    assert limited.get("/register/profile").status_code == 429
    r = limited.post("/register/udid?token=x", content=fake_udid_body())
    assert r.status_code == 429 and "retry-after" in r.headers
    assert 'ipa_store_rate_limited_total{route="register"} 2.0' in limited.get("/metrics").text


def test_rate_limit_keyed_by_last_forwarded_hop(limited):
    def go(xff):
        return limited.get("/auth/dev-login", headers={"X-Forwarded-For": xff}).status_code
    for _ in range(3):
        assert go("203.0.113.1") == 302
    assert go("203.0.113.1") == 429
    # a client prepending its own entries cannot get a fresh budget: the proxy's (last) entry counts
    assert go("198.51.100.7, 203.0.113.1") == 429
    assert go("203.0.113.2") == 302


def test_rate_limit_disabled_with_zero(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "0")
    for _ in range(50):
        assert client.get("/auth/dev-login").status_code == 302


def test_sliding_window_unit():
    from app.services.ratelimit import SlidingWindow, route_of
    now = [1000.0]
    w = SlidingWindow(max_keys=3, clock=lambda: now[0])
    assert [w.hit("a", 2) for _ in range(2)] == [0.0, 0.0]
    assert w.hit("a", 2) == pytest.approx(60.0)
    now[0] += 30
    assert w.hit("a", 2) == pytest.approx(30.0)  # refused hits are not counted
    now[0] += 30.5
    assert w.hit("a", 2) == 0.0  # the first two left the window
    # memory: at most max_keys keys, least recently seen evicted first
    for k in "bcd":
        w.hit(k, 2)
    assert len(w) == 3 and "a" not in w._hits
    now[0] += 61
    w.hit("e", 2)
    assert len(w) == 1  # idle keys are forgotten after a minute
    # lowering the limit applies at once
    w.hit("e", 5)
    assert w.hit("e", 1) > 0
    assert route_of("/auth/callback") == "auth" and route_of("/register/udid") == "register"
    assert route_of("/register") is None and route_of("/api/me") is None and route_of("/authx") is None
