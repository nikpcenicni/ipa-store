import plistlib
from ..config import settings


def build_manifest(bundle_id: str, version: str, title: str, version_id: int, token: str) -> bytes:
    doc = {"items": [{
        "assets": [{"kind": "software-package",
                    "url": f"{settings.base_url}/ipas/{version_id}.ipa?t={token}"}],
        "metadata": {"bundle-identifier": bundle_id, "bundle-version": version,
                     "kind": "software", "title": title},
    }]}
    return plistlib.dumps(doc, fmt=plistlib.FMT_XML)
