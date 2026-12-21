"""The p12 password passed in zsign's environment."""
import json
import os
import plistlib

from app import models as m
from app.services import jobs, signer
from conftest import H, login
from test_app import db_session, seed_published
from test_entitlements import TEAM
from test_field_issues import apollo_with_extensions

NEW = "com.example.store.apollo"


def _upload(client) -> tuple[int, int]:
    login(client, "admin@example.com", True)
    r = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", apollo_with_extensions())}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()["app_id"], r.json()["id"]


def _sign(client, vid: int) -> dict:
    assert client.post(f"/api/admin/versions/{vid}/sign", headers=H).status_code == 202
    assert jobs.wait_all(20)
    return client.get("/api/admin/jobs").json()[0]


def _argv(env) -> list:
    return json.loads(env["argv_log"].read_text().splitlines()[-1])


def _patch(client, app_id, **body):
    return client.patch(f"/api/admin/apps/{app_id}", json=body, headers=H)


# ------------------------------------------------------------------ password in the environment

def test_password_is_passed_in_the_environment_only(client, env, monkeypatch):
    monkeypatch.setenv("ZSIGN_P12_PASSWORD", "inherited-must-not-leak")
    _, vid = _upload(client)
    job = _sign(client, vid)
    assert job["status"] == "succeeded"
    argv = _argv(env)
    assert "-p" not in argv and "hunter2-secret" not in json.dumps(argv)
    sent = json.loads((env["tmp"] / "zsign-env.jsonl").read_text().splitlines()[-1])
    assert sent["password"] == "hunter2-secret"
    assert "hunter2-secret" not in json.dumps(client.get("/api/admin/jobs").json())


def test_no_password_removes_an_inherited_one(client, env, monkeypatch):
    monkeypatch.setenv("P12_PASSWORD", "")
    monkeypatch.setenv("ZSIGN_P12_PASSWORD", "inherited-must-not-leak")
    _, vid = _upload(client)
    assert _sign(client, vid)["status"] == "succeeded"
    sent = json.loads((env["tmp"] / "zsign-env.jsonl").read_text().splitlines()[-1])
    assert sent["password"] is None


def test_failed_sign_hints_at_the_patched_zsign(client, env, monkeypatch):
    fail = env["tmp"] / "failing-zsign"
    fail.write_text("#!/bin/sh\necho \"Can't load p12 or private key file\" >&2\nexit 1\n")
    fail.chmod(0o755)
    monkeypatch.setenv("ZSIGN_BIN", str(fail))
    _, vid = _upload(client)
    job = _sign(client, vid)
    assert job["status"] == "failed"
    assert "ZSIGN_P12_PASSWORD" in job["log"] and "hunter2-secret" not in job["log"]
