import plistlib
import uuid
from ..config import settings


def build_profile(token: str) -> bytes:
    url = f"{settings.base_url}/register/udid?token={token}"
    payload = {
        "PayloadType": "Profile Service",
        "PayloadVersion": 1,
        "PayloadIdentifier": "app.ipa-store.register-device",
        "PayloadUUID": str(uuid.uuid4()).upper(),
        "PayloadDisplayName": "IPA Store device registration",
        "PayloadDescription": "Sends this device's UDID to your IPA Store administrator.",
        "PayloadOrganization": "IPA Store",
        "PayloadContent": {
            "URL": url,
            "DeviceAttributes": ["UDID", "PRODUCT", "VERSION", "SERIAL", "DEVICE_NAME"],
            "Challenge": token,
        },
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML)
