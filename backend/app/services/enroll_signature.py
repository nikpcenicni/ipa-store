"""Checks that an enrollment answer was signed by an Apple device (docs/api-contract.md › Device registration).

iOS signs the answer with the identity Apple built into the device, issued by "Apple iPhone Device CA". The CMS check is
done by the openssl command: `cryptography` cannot verify PKCS#7."""
import logging
import os
import subprocess
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

log = logging.getLogger(__name__)
DEVICE_CA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "apple_iphone_device_ca.pem")


def signed_content(body: bytes) -> bytes | None:
    """What the device signed, or None when the signature is missing, wrong or not from an Apple device."""
    cmd = ["openssl", "cms", "-verify", "-inform", "DER", "-binary",
           # trust this one CA and nothing the system trusts
           "-CAfile", DEVICE_CA, "-no-CApath", "-no-CAstore", "-partial_chain",
           # Apple: ignore the validity dates. The CA is RSA-1024 with SHA-1, which the default level may refuse
           "-no_check_time", "-auth_level", "0", "-purpose", "any"]
    try:
        r = subprocess.run(cmd, input=body, capture_output=True, timeout=10, shell=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("cannot check the enrollment signature: %s", type(e).__name__)
        return None
    if r.returncode == 0 and r.stdout:
        return r.stdout
    reason = next((ln for ln in r.stderr.decode(errors="replace").splitlines() if "error" in ln.lower()), "unknown")
    log.warning("enrollment answer is not signed by an Apple device (certificates issued by: %s): %s",
                _issuers(body), reason[:200])
    return None


def _issuers(body: bytes) -> str:
    """Names of the CAs in the message, to tell an unknown Apple CA from a forgery. Never names the device."""
    try:
        certs = pkcs7.load_der_pkcs7_certificates(body)
        names = {str(a.value)[:80] for c in certs for a in c.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)}
    except Exception:  # anything can be posted here  # noqa: BLE001
        return "none readable"
    return repr(sorted(names)[:5])
