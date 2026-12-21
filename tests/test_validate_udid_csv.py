import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "validate-udid-csv.py"
HDR = "Device ID\tDevice Name\tDevice Platform\n"
NEW = "00008030-001A2B3C4D5E802E"
OLD = "a" * 40


def run(tmp_path, content, *args):
    f = tmp_path / "d.txt"
    f.write_text(content, encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPT), str(f), *args], capture_output=True, text=True)


def test_valid(tmp_path):
    r = run(tmp_path, HDR + f"{NEW}\tMy iPhone\tios\n{OLD}\tOld\tios\n")
    assert r.returncode == 0, r.stdout


def test_header_only_ok(tmp_path):
    assert run(tmp_path, HDR).returncode == 0


def test_bad_header(tmp_path):
    assert run(tmp_path, "UDID\tName\n").returncode == 1


def test_bad_udid(tmp_path):
    r = run(tmp_path, HDR + "nothex\tX\tios\n")
    assert r.returncode == 1 and "invalid UDID" in r.stdout


def test_duplicate(tmp_path):
    r = run(tmp_path, HDR + f"{NEW}\tA\tios\n{NEW.lower()}\tB\tios\n")
    assert r.returncode == 1 and "duplicate" in r.stdout


def test_long_name_and_platform(tmp_path):
    assert run(tmp_path, HDR + f"{NEW}\t{'x'*51}\tios\n").returncode == 1
    assert run(tmp_path, HDR + f"{NEW}\tA\tmac\n").returncode == 1


def test_csv_needs_flag(tmp_path):
    content = f"Device ID,Device Name\n{NEW},A\n"
    assert run(tmp_path, content).returncode == 1
    assert run(tmp_path, content, "--allow-csv").returncode == 0


def test_over_100_warns(tmp_path):
    rows = "".join(f"{i:08X}-{i:016X}\tD{i}\tios\n" for i in range(101))
    r = run(tmp_path, HDR + rows)
    assert r.returncode == 0 and "WARN" in r.stdout
