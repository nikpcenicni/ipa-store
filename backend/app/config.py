"""Settings read lazily from the environment (so tests can change them)."""
import os


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


class _Settings:
    @property
    def app_version(self): return _env("APP_VERSION", "0.0.0+dev")  # baked into the image at build time
    @property
    def base_url(self): return _env("BASE_URL", "http://localhost:8080").rstrip("/")
    @property
    def database_url(self): return _env("DATABASE_URL", "sqlite:////data/store.db")
    @property
    def storage_dir(self): return _env("STORAGE_DIR", "/storage")
    @property
    def session_secret(self): return _env("SESSION_SECRET")
    @property
    def oidc_issuer(self): return _env("OIDC_ISSUER").rstrip("/")
    @property
    def oidc_client_id(self): return _env("OIDC_CLIENT_ID")
    @property
    def oidc_client_secret(self): return _env("OIDC_CLIENT_SECRET")
    @property
    def oidc_scopes(self): return _env("OIDC_SCOPES", "openid email profile groups")
    @property
    def oidc_role_claim(self): return _env("OIDC_ROLE_CLAIM", "groups")
    @property
    def oidc_admin_value(self): return _env("OIDC_ADMIN_VALUE", "ipa-store-admins")
    @property
    def oidc_require_email_verified(self): return _env("OIDC_REQUIRE_EMAIL_VERIFIED", "1") == "1"
    @property
    def oidc_rp_logout(self): return _env("OIDC_RP_LOGOUT", "1") == "1"
    @property
    def allow_dev_login(self): return _env("ALLOW_DEV_LOGIN", "0") == "1"
    @property
    def p12_path(self): return _env("P12_PATH", "/certs/dist.p12")
    @property
    def p12_password(self): return _env("P12_PASSWORD")
    @property
    def prov_path(self): return _env("PROV_PATH", "/certs/adhoc.mobileprovision")
    @property
    def zsign_bin(self): return _env("ZSIGN_BIN", "zsign")
    @property
    def signing_team_id(self): return _env("SIGNING_TEAM_ID").strip().upper()
    @property
    def source_allowed_hosts(self):
        return {h.strip().lower() for h in _env("SOURCE_ALLOWED_HOSTS").split(",") if h.strip()}
    @property
    def source_allow_http(self): return _env("SOURCE_ALLOW_HTTP", "0") == "1"  # local development only
    @property
    def sources_config(self): return _env("SOURCES_CONFIG")
    @property
    def github_token(self): return _env("GITHUB_TOKEN").strip()  # sent only to api.github.com
    @property
    def ios_builds_url(self): return _env("IOS_BUILDS_URL").strip()
    @property
    def ios_builds_sync_hours(self): return max(1, _int("IOS_BUILDS_SYNC_HOURS", 24))
    @property
    def source_sync_hours(self): return max(0, _int("SOURCE_SYNC_HOURS", 6))  # 0 = no automatic sync
    @property
    def expiry_warn_days(self): return min(365, max(1, _int("EXPIRY_WARN_DAYS", 30)))
    @property
    def device_limit(self): return _int("DEVICE_LIMIT", 100)
    @property
    def device_warn(self): return _int("DEVICE_WARN", 80)
    @property
    def install_token_ttl(self): return _int("INSTALL_TOKEN_TTL", 3600)
    @property
    def reg_token_ttl(self): return _int("REG_TOKEN_TTL", 900)
    @property
    def enroll_require_signature(self): return _env("ENROLL_REQUIRE_SIGNATURE", "0") == "1"
    @property
    def session_max_age(self): return max(300, _int("SESSION_MAX_AGE", 12 * 3600))
    @property
    def app_token_max_age(self): return max(300, _int("APP_TOKEN_MAX_AGE", 30 * 24 * 3600))
    # --- App sync (opt-in MDM profile) ---
    @property
    def mdm_enabled(self): return _env("MDM_ENABLED", "0") == "1"
    @property
    def mdm_push_cert_path(self): return _env("MDM_PUSH_CERT_PATH", "/certs/mdm-push.pem")
    @property
    def mdm_push_key_path(self): return _env("MDM_PUSH_KEY_PATH", "/certs/mdm-push.key")
    @property
    def mdm_sync_hours(self): return max(1, _int("MDM_SYNC_HOURS", 24))
    @property
    def metrics_token(self): return _env("METRICS_TOKEN")
    @property
    def rate_limit_per_minute(self): return max(0, _int("RATE_LIMIT_PER_MINUTE", 30))  # 0 disables
    @property
    def gotify_url(self): return _env("GOTIFY_URL").rstrip("/")
    @property
    def gotify_token(self): return _env("GOTIFY_TOKEN")
    @property
    def smtp_host(self): return _env("SMTP_HOST")
    @property
    def smtp_port(self): return _int("SMTP_PORT", 587)
    @property
    def smtp_tls(self): return _env("SMTP_TLS", "starttls").strip().lower()  # starttls | ssl | none
    @property
    def smtp_user(self): return _env("SMTP_USER")
    @property
    def smtp_password(self): return _env("SMTP_PASSWORD")
    @property
    def smtp_from(self): return _env("SMTP_FROM")
    @property
    def notify_email_to(self): return _env("NOTIFY_EMAIL_TO")
    # --- App Store Connect automation (opt-in) ---
    @property
    def asc_enabled(self): return _env("ASC_ENABLED", "0") == "1"
    @property
    def asc_key_id(self): return _env("ASC_KEY_ID")
    @property
    def asc_issuer_id(self): return _env("ASC_ISSUER_ID")
    @property
    def asc_key_path(self): return _env("ASC_KEY_PATH", "/certs/AuthKey.p8")
    @property
    def asc_bundle_id(self): return _env("ASC_BUNDLE_ID", "*")
    @property
    def asc_certificate_id(self): return _env("ASC_CERTIFICATE_ID")
    @property
    def asc_auto_sync(self): return _env("ASC_AUTO_SYNC", "1") == "1"
    @property
    def asc_profile_name(self): return _env("ASC_PROFILE_NAME", "ipa-store adhoc")
    @property
    def asc_signing_dir(self): return _env("ASC_SIGNING_DIR", "/data/signing")
    @property
    def asc_api_base(self): return _env("ASC_API_BASE", "https://api.appstoreconnect.apple.com").rstrip("/")

    @property
    def https_only(self): return self.base_url.startswith("https://")

    # fixed limits
    max_download_bytes = 4 * 1024 ** 3
    max_source_json_bytes = 50 * 1024 ** 2


settings = _Settings()
