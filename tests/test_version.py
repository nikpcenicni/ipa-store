import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("version", ROOT / "scripts" / "version.py")
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)

CHANGELOG = """# Changelog

## [Unreleased]

### Added
- new thing

### Fixed

## [0.1.0] - 2026-01-01

### Added
- first

[Unreleased]: https://example.com/r/compare/v0.1.0...HEAD
[0.1.0]: https://example.com/r/releases/tag/v0.1.0
"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A copy of the versioned files, with the module pointed at it."""
    for rel in ("deploy/helm/ipa-store/Chart.yaml", "frontend/package.json", "frontend/package-lock.json"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    (tmp_path / "VERSION").write_text(version.read_version() + "\n")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    for name, rel in (("VERSION_FILE", "VERSION"), ("CHART", "deploy/helm/ipa-store/Chart.yaml"),
                      ("PACKAGE", "frontend/package.json"), ("LOCK", "frontend/package-lock.json"),
                      ("CHANGELOG", "CHANGELOG.md")):
        monkeypatch.setattr(version, name, tmp_path / rel)
    version.write_version("0.1.0")
    return tmp_path


def test_repository_versions_agree():
    assert version.check() == []


def test_semver_parsing():
    assert version.parse("1.2.3") == (1, 2, 3, "")
    assert version.parse("1.0.0-rc.1") == (1, 0, 0, "rc.1")
    assert version.parse("0.3.0+main.abc123")[:3] == (0, 3, 0)
    for bad in ("1.2", "v1.2.3", "01.2.3", "1.2.3-", "latest"):
        with pytest.raises(version.VersionError):
            version.parse(bad)


def test_ordering():
    order = ["0.9.0", "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-beta", "1.0.0-rc.1", "1.0.0-rc.2", "1.0.0", "1.0.1", "1.1.0"]
    assert sorted(order, key=version.sort_key) == order


@pytest.mark.parametrize("cur,part,new", [
    ("0.1.0", "patch", "0.1.1"), ("0.1.3", "minor", "0.2.0"), ("0.9.9", "major", "1.0.0"),
    ("1.0.0-rc.2", "patch", "1.0.0"), ("1.4.2", "major", "2.0.0"),
])
def test_bumped(cur, part, new):
    assert version.bumped(cur, part) == new


@pytest.mark.parametrize("body,cur,expected", [
    ("### Fixed\n- a bug\n", "1.2.3", "patch"),
    ("### Security\n- a CVE\n", "1.2.3", "patch"),
    ("### Added\n- feature\n### Fixed\n- bug\n", "1.2.3", "minor"),
    ("### Deprecated\n- OLD_VAR\n", "1.2.3", "minor"),
    ("### Changed\n- **Breaking**: renamed X\n", "1.2.3", "major"),
    ("### Removed\n- OLD_VAR\n", "1.2.3", "major"),
    ("### Changed\n- **Breaking**: renamed X\n", "0.4.0", "minor"),   # 0.x: breaking bumps minor
    ("### Added\n\n### Fixed\n- bug\n", "1.2.3", "patch"),             # empty headings are ignored
])
def test_suggest(body, cur, expected):
    text = f"# C\n\n## [Unreleased]\n\n{body}\n## [1.0.0] - 2026-01-01\n- x\n"
    assert version.suggest(cur, text)[0] == expected


def test_suggest_empty_unreleased():
    with pytest.raises(version.VersionError):
        version.suggest("1.0.0", "## [Unreleased]\n\n### Added\n\n## [1.0.0]\n")


def test_check_reports_mismatch_and_tag(repo):
    assert version.check("v0.1.0") == []
    assert "does not match" in version.check("v0.1.1")[0]
    pkg = json.loads((repo / "frontend/package.json").read_text())
    pkg["version"] = "9.9.9"
    (repo / "frontend/package.json").write_text(json.dumps(pkg))
    assert any("package.json" in p for p in version.check())


def test_bump_auto_updates_everything(repo, capsys):
    assert version.main(["bump", "auto", "--date", "2026-02-03"]) == 0
    assert capsys.readouterr().out.strip() == "0.2.0"
    assert version.check("v0.2.0") == []
    assert version.chart_fields((repo / "deploy/helm/ipa-store/Chart.yaml").read_text()) == \
        {"version": "0.2.0", "appVersion": "0.2.0"}
    text = (repo / "CHANGELOG.md").read_text()
    assert "## [Unreleased]\n\n## [0.2.0] - 2026-02-03\n\n### Added\n- new thing\n\n## [0.1.0]" in text
    assert "### Fixed" not in text.split("## [0.1.0]")[0]          # empty heading dropped
    assert "[Unreleased]: https://github.com/nikpcenicni/ipa-store/compare/v0.2.0...HEAD" in text
    assert "[0.2.0]: https://github.com/nikpcenicni/ipa-store/compare/v0.1.0...v0.2.0" in text
    assert version.changelog_section("0.2.0", text) == "### Added\n- new thing"
    # nothing left to release
    assert version.main(["bump", "patch"]) == 2


def test_bump_explicit_prerelease_then_final(repo):
    assert version.main(["bump", "v1.0.0-rc.1", "--date", "2026-02-03"]) == 0
    assert version.read_version() == "1.0.0-rc.1"
    (repo / "CHANGELOG.md").write_text((repo / "CHANGELOG.md").read_text().replace(
        "## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- rc bug\n", 1))
    assert version.main(["bump", "patch", "--date", "2026-02-10"]) == 0
    assert version.read_version() == "1.0.0"


def test_bump_refuses_going_backwards(repo):
    assert version.main(["bump", "0.0.9"]) == 2
    assert version.main(["bump", "0.1.0"]) == 2
    assert version.read_version() == "0.1.0"


def test_notes(repo, capsys):
    assert version.main(["notes", "v0.1.0"]) == 0
    assert capsys.readouterr().out.strip() == "### Added\n- first"
    assert version.main(["notes", "7.7.7"]) == 2


def test_first_release_when_unreleased_is_last(repo):
    (repo / "CHANGELOG.md").write_text("# C\n\n## [Unreleased]\n\n### Added\n- everything\n")
    version.write_version("0.0.0")
    assert version.main(["bump", "auto", "--date", "2026-02-03"]) == 0
    text = (repo / "CHANGELOG.md").read_text()
    assert version.read_version() == "0.1.0"
    assert text.endswith("## [0.1.0] - 2026-02-03\n\n### Added\n- everything\n\n"
                         "[Unreleased]: https://github.com/nikpcenicni/ipa-store/compare/v0.1.0...HEAD\n"
                         "[0.1.0]: https://github.com/nikpcenicni/ipa-store/releases/tag/v0.1.0\n")
    # a second release keeps the link block at the bottom
    text = text.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- bug\n", 1)
    (repo / "CHANGELOG.md").write_text(text)
    assert version.main(["bump", "auto", "--date", "2026-02-04"]) == 0
    text = (repo / "CHANGELOG.md").read_text()
    assert text.index("## [0.1.1]") < text.index("## [0.1.0]") < text.index("[Unreleased]: ")
    assert "[0.1.1]: https://github.com/nikpcenicni/ipa-store/compare/v0.1.0...v0.1.1" in text
    assert version.changelog_section("0.1.0", text) == "### Added\n- everything"


def test_final_release_collects_prerelease_notes(repo):
    assert version.main(["bump", "1.0.0-rc.1", "--date", "2026-03-01"]) == 0
    text = (repo / "CHANGELOG.md").read_text()
    (repo / "CHANGELOG.md").write_text(text.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- rc fix\n", 1))
    assert version.main(["bump", "1.0.0-rc.2", "--date", "2026-03-05"]) == 0
    assert version.main(["bump", "1.0.0", "--date", "2026-03-10"]) == 0   # nothing new since rc.2
    text = (repo / "CHANGELOG.md").read_text()
    assert version.changelog_section("1.0.0", text) == "### Added\n- new thing\n\n### Fixed\n- rc fix"
    assert version.changelog_section("1.0.0-rc.1", text) == "### Added\n- new thing"
