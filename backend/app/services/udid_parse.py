import plistlib


class BadUdidBody(ValueError):
    pass


def parse_udid_body(body: bytes) -> dict:
    """Extract the XML plist embedded in the PKCS#7 blob iOS posts."""
    start = body.find(b"<?xml")
    end = body.rfind(b"</plist>")
    if start < 0 or end < 0 or end < start:
        raise BadUdidBody("no plist found")
    try:
        data = plistlib.loads(body[start:end + len(b"</plist>")])
    except Exception as e:  # noqa: BLE001
        raise BadUdidBody(f"bad plist: {e}") from e
    if not isinstance(data, dict) or not data.get("UDID"):
        raise BadUdidBody("UDID missing")
    return data
