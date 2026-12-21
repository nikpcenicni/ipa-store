"""Entitlements built for re-signing with a wildcard Ad Hoc profile (see app/services/entitlements.py)."""
import io
import os
import plistlib
import struct
import zipfile

import pytest


from app.services import entitlements, jobs
from conftest import H, login

TEAM = "NEWTEAM123"
APOLLO = {
    "application-identifier": "OLDTEAM456.com.christianselig.Apollo",
    "com.apple.developer.team-identifier": "OLDTEAM456",
    "keychain-access-groups": ["OLDTEAM456.com.christianselig.Apollo", "OLDTEAM456.shared", "com.apple.token",
                               "OTHERTEAM9.foreign"],
    "get-task-allow": True,
    "com.apple.security.application-groups": ["group.com.christianselig.apollo"],
    "aps-environment": "production",
    "com.apple.developer.associated-domains": ["applinks:apollo.app"],
    "com.apple.developer.weatherkit": True,
}


def superblob(ents: dict | None) -> bytes:
    blobs = []
    if ents is not None:
        xml = plistlib.dumps(ents)
        blobs.append((5, struct.pack(">II", 0xFADE7171, 8 + len(xml)) + xml))
    blobs.insert(0, (0, struct.pack(">II", 0xFADE0C02, 8)))  # code directory placeholder
    head = 12 + 8 * len(blobs)
    index, body, off = b"", b"", head
    for typ, b in blobs:
        index += struct.pack(">II", typ, off)
        body += b
        off += len(b)
    return struct.pack(">III", 0xFADE0CC0, off, len(blobs)) + index + body


def macho(ents: dict | None, signed=True) -> bytes:
    sig = superblob(ents)
    cmds = []
    if signed:
        cmds.append(None)  # filled once dataoff is known
    other = struct.pack("<II", 0x19, 16) + b"\0" * 8  # some other load command first
    sizeofcmds = len(other) + (16 if signed else 0)
    hdr = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1 + signed, sizeofcmds, 0, 0)
    dataoff = len(hdr) + sizeofcmds + 64
    lc = struct.pack("<IIII", 0x1D, 16, dataoff, len(sig)) if signed else b""
    out = hdr + other + lc
    return out + b"\0" * (dataoff - len(out)) + (sig if signed else b"")


def fat(thin_arm64: bytes) -> bytes:
    other = struct.pack("<IiiIIIII", 0xFEEDFACE, 7, 3, 2, 0, 0, 0, 0)  # an i386 slice listed first
    off1, off2 = 4096, 8192
    head = struct.pack(">II", 0xCAFEBABE, 2) + struct.pack(">iiIII", 7, 3, off1, len(other), 12) \
        + struct.pack(">iiIII", 0x0100000C, 0, off2, len(thin_arm64), 14)
    return head.ljust(off1, b"\0") + other.ljust(off2 - off1, b"\0") + thin_arm64


def ipa(binary: bytes, bundle_id="com.christianselig.Apollo", exe="Apollo") -> bytes:
    info = {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": "1.15", "CFBundleVersion": "100",
            "CFBundleExecutable": exe, "CFBundleDisplayName": "Apollo"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/Apollo.app/Info.plist", plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
        z.writestr(f"Payload/Apollo.app/{exe}", binary)
        z.writestr("Payload/Apollo.app/PlugIns/Ext.appex/Info.plist", plistlib.dumps({"CFBundleIdentifier": "x"}))
    return buf.getvalue()


def test_reads_entitlements_from_thin_and_fat_binaries(tmp_path):
    for binary in (macho(APOLLO), fat(macho(APOLLO))):
        p = tmp_path / "a.ipa"
        p.write_bytes(ipa(binary))
        assert entitlements.read_app(str(p)) == ("com.christianselig.Apollo", APOLLO)


def test_unsigned_or_entitlement_free_binary_gives_empty(tmp_path):
    for binary in (macho(None), macho(None, signed=False)):
        p = tmp_path / "a.ipa"
        p.write_bytes(ipa(binary))
        assert entitlements.read_app(str(p))[1] == {}


@pytest.mark.parametrize("binary", [b"", b"\0" * 64, b"\xcf\xfa\xed\xfe" + b"\xff" * 60,
                                    macho(APOLLO)[:200]])
def test_garbage_binary_raises_entitlements_error(tmp_path, binary):
    p = tmp_path / "a.ipa"
    p.write_bytes(ipa(binary))
    with pytest.raises(entitlements.EntitlementsError):
        entitlements.read_app(str(p))


def test_executable_name_cannot_escape_bundle(tmp_path):
    p = tmp_path / "a.ipa"
    p.write_bytes(ipa(macho(APOLLO), exe="../../evil"))
    with pytest.raises(entitlements.EntitlementsError, match="CFBundleExecutable"):
        entitlements.read_app(str(p))


def test_build_rewrites_team_and_drops_what_wildcard_cannot_grant():
    profile_like = {**APOLLO, "com.apple.security.hardened-process.dyld-ro": "*"}
    ents, dropped = entitlements.build(profile_like, "com.christianselig.Apollo", TEAM)
    assert ents == {
        "application-identifier": f"{TEAM}.com.christianselig.Apollo",
        "com.apple.developer.team-identifier": TEAM,
        "keychain-access-groups": [f"{TEAM}.com.christianselig.Apollo", f"{TEAM}.shared", "com.apple.token"],
        "get-task-allow": False,
    }
    assert dropped == sorted(["com.apple.security.application-groups", "aps-environment",
                              "com.apple.developer.associated-domains", "com.apple.developer.weatherkit",
                              "com.apple.security.hardened-process.dyld-ro"])
    assert not any("*" in str(v) for v in ents.values())


def test_build_without_app_entitlements_and_bad_team():
    ents, dropped = entitlements.build({}, "com.example.app", TEAM)
    assert ents["keychain-access-groups"] == [f"{TEAM}.com.example.app"] and dropped == []
    with pytest.raises(entitlements.EntitlementsError):
        entitlements.build({}, "com.example.app", "VSPG89DF28.*")


def _publish_ipa(client, data: bytes) -> int:
    login(client, "admin@example.com", True)
    r = client.post("/api/admin/apps/upload", files={"file": ("a.ipa", data)}, headers=H)
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    client.post(f"/api/admin/versions/{vid}/sign", headers=H)
    assert jobs.wait_all(20)
    return vid


def test_sign_passes_built_entitlements_to_zsign(client, env, monkeypatch):
    monkeypatch.setenv("SIGNING_TEAM_ID", TEAM.lower())
    _publish_ipa(client, ipa(fat(macho(APOLLO))))
    argv = [__import__("json").loads(x) for x in env["argv_log"].read_text().splitlines()][-1]
    assert "-e" in argv and argv.index("-e") > argv.index("-m")
    sent = plistlib.loads((env["tmp"] / "zsign-entitlements.plist").read_bytes())
    assert sent["application-identifier"] == f"{TEAM}.com.christianselig.Apollo" and sent["get-task-allow"] is False
    assert not os.path.exists(argv[argv.index("-e") + 1])  # temp file removed after signing
    log = client.get("/api/admin/jobs").json()[0]["log"]
    assert "dropped entitlements" in log and "aps-environment" in log
    v = client.get("/api/admin/versions").json()[0]
    assert v["status"] == "signed"


def test_sign_without_team_id_keeps_old_behaviour_and_warns(client, env, monkeypatch):
    monkeypatch.delenv("SIGNING_TEAM_ID", raising=False)
    _publish_ipa(client, ipa(macho(APOLLO)))
    argv = [__import__("json").loads(x) for x in env["argv_log"].read_text().splitlines()][-1]
    assert "-e" not in argv
    assert "SIGNING_TEAM_ID is not set" in client.get("/api/admin/jobs").json()[0]["log"]


def test_sign_with_unreadable_binary_uses_minimal_set(client, env, monkeypatch):
    monkeypatch.setenv("SIGNING_TEAM_ID", TEAM)
    _publish_ipa(client, ipa(b"not a mach-o"))
    sent = plistlib.loads((env["tmp"] / "zsign-entitlements.plist").read_bytes())
    assert sent["application-identifier"] == f"{TEAM}.com.christianselig.Apollo"
    assert "could not read the app's entitlements" in client.get("/api/admin/jobs").json()[0]["log"]
