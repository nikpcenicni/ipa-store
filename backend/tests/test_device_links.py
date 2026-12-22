"""Importing devices registered before the store existed, and linking them to accounts."""
import plistlib

from app import db as dbm, models as m
from conftest import H, login, fake_udid_body
from test_asc import asc_env, wait, jobs_list, publish_one  # noqa: F401  (fixture re-export)

U1 = "00008110-000A1B2C3D4E5F70"
U2 = "a" * 40
APPLE_FILE = f"Device ID\tDevice Name\tDevice Platform\n{U1}\tAlice's iPhone\tios\n{U2}\tBob's iPad\tios\n".encode()


def enroll(client, email, udid, name="Phone"):
    login(client, email)
    tok = plistlib.loads(client.get("/register/profile").content)["PayloadContent"]["Challenge"]
    r = client.post(f"/register/udid?token={tok}", content=fake_udid_body(udid, name))
    assert r.status_code == 301
    return r.headers["location"].split("status=")[1].split("&")[0]


def admin(client):
    login(client, "admin@example.com", True)


def devices(client):
    admin(client)
    return {d["udid"]: d for d in client.get("/api/admin/devices").json()["devices"]}


def import_file(client, data=APPLE_FILE, name="devices.txt"):
    admin(client)
    return client.post("/api/admin/devices/import", headers=H, files={"file": (name, data)})


def test_import_apple_file_creates_unowned_approved_devices(client):
    r = import_file(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["imported"] == 2 and body["skipped"] == [] and body["job_id"] is None  # nothing published
    assert body["quota"]["counted"] == 2
    ds = devices(client)
    assert {ds[U1]["status"], ds[U2]["status"]} == {"approved"}
    assert ds[U1]["user_email"] is None and ds[U1]["claim_email"] is None
    assert ds[U1]["name"] == "Alice's iPhone"


def test_import_skips_duplicates_invalid_and_other_platforms(client):
    import_file(client)
    data = f"udid,name,platform\n{U1},dup,ios\nnot-a-udid,x,ios\n{'b' * 40},Mac,macos\n{'c' * 40},New\n".encode()
    body = import_file(client, data, "d.csv").json()
    assert body["imported"] == 1
    reasons = {s["udid"]: s["reason"] for s in body["skipped"]}
    assert reasons[U1] == "already in the store"
    assert reasons["not-a-udid"] == "invalid UDID"
    assert "macos" in reasons["b" * 40]


def test_import_rejects_bad_files_and_needs_admin(client):
    assert import_file(client, b"", "e.txt").status_code == 400
    assert import_file(client, b"\xff\xfe\x00bad", "e.txt").status_code == 400
    login(client, "u@example.com")
    assert client.post("/api/admin/devices/import", headers=H,
                       files={"file": ("d.txt", APPLE_FILE)}).status_code == 403
    admin(client)
    assert client.post("/api/admin/devices/import", files={"file": ("d.txt", APPLE_FILE)}).status_code == 403


def test_import_resigns_when_apps_published(asc_env, client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ASC_AUTO_SYNC", "0")
    admin(client)
    publish_one(client)
    body = import_file(client).json()
    assert body["job_id"] is not None
    wait()
    assert jobs_list(client)["resign_all"]["status"] == "succeeded"


def test_enrolling_unowned_imported_device_links_it(client):
    import_file(client)
    assert enroll(client, "alice@example.com", U1) == "linked"
    ds = devices(client)
    assert ds[U1]["user_email"] == "alice@example.com" and ds[U1]["status"] == "approved"
    assert enroll(client, "alice@example.com", U1) == "already-linked"
    assert enroll(client, "mallory@example.com", U1) == "owned-by-other"
    assert devices(client)[U1]["user_email"] == "alice@example.com"


def test_new_device_still_pending(client):
    assert enroll(client, "alice@example.com", U1) == "pending"
    assert devices(client)[U1]["status"] == "pending"


def test_assign_existing_user_links_immediately(client):
    login(client, "bob@example.com")
    import_file(client)
    did = devices(client)[U2]["id"]
    r = client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": " Bob@Example.com "})
    assert r.status_code == 200
    assert r.json()["user_email"] == "bob@example.com" and r.json()["claim_email"] is None
    assert r.json()["status"] == "approved"
    login(client, "bob@example.com")
    assert [d["udid"] for d in client.get("/api/devices/mine").json()] == [U2]


def test_assign_unknown_email_creates_claim_applied_at_login(client):
    import_file(client)
    did = devices(client)[U1]["id"]
    r = client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "carol@example.com"})
    assert r.json()["user_email"] is None and r.json()["claim_email"] == "carol@example.com"
    # someone else enrolling the claimed device does not take it
    assert enroll(client, "mallory@example.com", U1) == "owned-by-other"
    login(client, "carol@example.com")
    assert [d["udid"] for d in client.get("/api/devices/mine").json()] == [U1]
    ds = devices(client)
    assert ds[U1]["user_email"] == "carol@example.com" and ds[U1]["claim_email"] is None
    db = dbm.SessionLocal()
    assert db.query(m.DeviceClaim).count() == 0
    actions = {a.action for a in db.query(m.AuditLog)}
    db.close()
    assert {"device.import", "device.assign", "device.link"} <= actions


def test_claimed_device_links_when_claimant_enrolls_first(client):
    import_file(client)
    did = devices(client)[U1]["id"]
    client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "dave@example.com"})
    # dave logs in: claim applied at login, so enrolling reports already-linked
    assert enroll(client, "dave@example.com", U1) == "already-linked"


def test_unassign_and_reassign(client):
    login(client, "bob@example.com")
    import_file(client)
    did = devices(client)[U2]["id"]
    client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "bob@example.com"})
    r = client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": None})
    assert r.json()["user_email"] is None and r.json()["claim_email"] is None
    assert client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "nope"}).status_code == 400
    assert client.post("/api/admin/devices/99999/assign", headers=H, json={"email": None}).status_code == 404


def test_import_apple_disabled_by_default(client):
    admin(client)
    assert client.post("/api/admin/devices/import-apple", headers=H).status_code == 409


def test_import_apple_lists_team_devices(asc_env, client):  # noqa: F811
    fake = asc_env["fake"]
    fake.devices["D1"] = {"udid": U1, "name": "Alice's iPhone", "status": "ENABLED"}
    fake.devices["D2"] = {"udid": U2, "name": "Old iPad", "status": "DISABLED"}
    admin(client)
    body = client.post("/api/admin/devices/import-apple", headers=H).json()
    assert body["imported"] == 2
    wait()
    ds = devices(client)
    assert ds[U1]["status"] == "approved" and ds[U2]["status"] == "disabled"
    assert body["quota"]["counted"] == 2
    again = client.post("/api/admin/devices/import-apple", headers=H).json()
    assert again["imported"] == 0 and len(again["skipped"]) == 2


def _post_udid(client, email, udid):
    login(client, email)
    tok = plistlib.loads(client.get("/register/profile").content)["PayloadContent"]["Challenge"]
    return client.post(f"/register/udid?token={tok}", content=fake_udid_body(udid, "attacker"))


def test_enroll_rejects_wildcard_and_malformed_udids(client):
    assert enroll(client, "alice@example.com", U1, "Alice's iPhone") == "pending"
    for bad in ("%", "_" * 40, "00008110%", "not-a-udid", U1 + "0"):
        assert _post_udid(client, "mallory@example.com", bad).status_code == 400, bad
    d = devices(client)
    assert list(d) == [U1]
    assert d[U1]["user_email"] == "alice@example.com" and d[U1]["name"] == "Alice's iPhone"


def test_enroll_matches_udid_case_insensitively(client):
    assert enroll(client, "alice@example.com", U2) == "pending"
    assert enroll(client, "alice@example.com", U2.upper(), "Renamed") == "pending"
    d = devices(client)
    assert list(d) == [U2] and d[U2]["name"] == "Renamed"


def test_enroll_by_other_account_changes_nothing(client):
    assert enroll(client, "alice@example.com", U1, "Alice's iPhone") == "pending"
    db = dbm.SessionLocal()
    dev = db.query(m.Device).one()
    dev.status = "approved"
    db.commit()
    db.close()
    assert enroll(client, "mallory@example.com", U1, "pwned") == "owned-by-other"
    d = devices(client)[U1]
    assert d["name"] == "Alice's iPhone" and d["model"] == "iPhone14,5" and d["user_email"] == "alice@example.com"


def assign_bulk(client, data, name="assign.csv"):
    admin(client)
    return client.post("/api/admin/devices/assign-bulk", headers=H, files={"file": (name, data)})


def test_bulk_assign_links_known_users_and_claims_the_rest(client):
    login(client, "bob@example.com")
    import_file(client)
    data = f"udid,email\n{U1.lower()},Carol@Example.com\n{U2},bob@example.com\n".encode()
    r = assign_bulk(client, data)
    assert r.status_code == 200, r.text
    assert r.json() == {"assigned": 1, "claimed": 1, "skipped": []}
    ds = devices(client)
    assert ds[U2]["user_email"] == "bob@example.com"
    assert ds[U1]["user_email"] is None and ds[U1]["claim_email"] == "carol@example.com"
    login(client, "carol@example.com")
    assert [d["udid"] for d in client.get("/api/devices/mine").json()] == [U1]


def test_bulk_assign_skips_bad_rows_and_never_takes_owned_devices(client):
    login(client, "bob@example.com")
    import_file(client)
    did = devices(client)[U2]["id"]
    client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "bob@example.com"})
    data = (f"{U1}\tcarol@example.com\n{U1}\tdave@example.com\n{U2}\tbob@example.com\n{U2}\tmallory@example.com\n"
            f"{'d' * 40}\te@example.com\nnot-a-udid\tx@example.com\n").encode()
    body = assign_bulk(client, data, "a.txt").json()
    assert body["assigned"] == 0 and body["claimed"] == 1
    reasons = [(s["udid"], s["reason"]) for s in body["skipped"]]
    assert reasons == [
        (U1, "duplicate row"),
        (U2, "already assigned to this user"),
        (U2, "duplicate row"),
        ("d" * 40, "not in the store (import it first)"),
        ("not-a-udid", "invalid UDID"),
    ]
    # missing and invalid emails, on a fresh file
    body = assign_bulk(client, f"{U1}\n{U1.lower()},nope\n".encode()).json()
    assert [s["reason"] for s in body["skipped"]] == ["missing email", "duplicate row"]
    body = assign_bulk(client, f"{U1},nope\n".encode()).json()
    assert [s["reason"] for s in body["skipped"]] == ["invalid email"]
    assert devices(client)[U2]["user_email"] == "bob@example.com"


def test_bulk_assign_does_not_reassign_another_users_device(client):
    login(client, "bob@example.com")
    import_file(client)
    did = devices(client)[U2]["id"]
    client.post(f"/api/admin/devices/{did}/assign", headers=H, json={"email": "bob@example.com"})
    body = assign_bulk(client, f"{U2},mallory@example.com\n".encode()).json()
    assert body["skipped"] == [{"udid": U2, "reason": "belongs to another user"}]
    assert devices(client)[U2]["user_email"] == "bob@example.com"


def test_bulk_assign_rejects_bad_files_and_needs_admin_and_csrf(client):
    assert assign_bulk(client, b"").status_code == 400
    assert assign_bulk(client, b"\xff\xfe\x00bad").status_code == 400
    assert assign_bulk(client, b"x" * (1024 * 1024 + 1)).status_code == 413
    rows = "".join(f"{i:040x},a@example.com\n" for i in range(1001)).encode()
    assert assign_bulk(client, rows).status_code == 400
    assert client.post("/api/admin/devices/assign-bulk", files={"file": ("a.csv", b"x")}).status_code == 403
    login(client, "u@example.com")
    assert client.post("/api/admin/devices/assign-bulk", headers=H,
                       files={"file": ("a.csv", b"x")}).status_code == 403
