from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (String, Integer, BigInteger, Text, DateTime, Boolean, ForeignKey,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Naive UTC (SQLite drops tzinfo anyway)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    sub: Mapped[str] = mapped_column(String(255), unique=True)
    email: Mapped[str] = mapped_column(String(320), default="")
    name: Mapped[str] = mapped_column(String(255), default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AppToken(Base):
    """A sign-in of the iPhone/iPad app (docs/api-contract.md › App sign-in). Only an HMAC of the token is stored."""
    __tablename__ = "app_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # the sign-in; lifetimes count from here
    # added in 0.6, to tell sign-ins apart: the model the app reports, and when the token was last used
    device_model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AppLoginCode(Base):
    """One-time code handed to the app after the IdP login, exchanged for an AppToken with the PKCE verifier."""
    __tablename__ = "app_login_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_challenge: Mapped[str] = mapped_column(String(43))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    udid: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    model: Mapped[str] = mapped_column(String(64), default="")
    os_version: Mapped[str] = mapped_column(String(64), default="")
    serial: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # the last enrollment was signed by an Apple device; None = imported, or enrolled before 0.6
    udid_verified: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    user: Mapped[Optional[User]] = relationship()


class RegistrationToken(Base):
    __tablename__ = "registration_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(128), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # what the token was used for, so iOS retrying the same enrollment gets the same answer
    used_udid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    used_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(Text, unique=True)
    etag: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    body_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # added in 0.3: None means "altstore"; GitHub sources map to one app (app_id)
    kind: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    asset_pattern: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    include_prereleases: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    app_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # added in 0.4: sign (and publish) a new newest version after a sync; None = off
    auto_sign: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    auto_publish: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    last_auto_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class App(Base):
    __tablename__ = "apps"
    id: Mapped[int] = mapped_column(primary_key=True)
    bundle_id: Mapped[str] = mapped_column(String(255), unique=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    developer: Mapped[str] = mapped_column(String(255), default="")
    icon_url: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # App Store app with the same bundle ID, which must be deleted before this build installs (set by an admin)
    replaces_app: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # category from the AltStore source (refreshed on sync) and the admin's choice, which wins
    source_category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # bundle ID to sign under instead of bundle_id (zsign -b), e.g. to install next to the App Store app
    signing_bundle_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    versions: Mapped[list["AppVersion"]] = relationship(back_populates="app", order_by="AppVersion.id")


class AppVersion(Base):
    __tablename__ = "app_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(64))
    build_version: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
    size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), nullable=True)
    download_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # os.stat of the provisioning profile this version was last signed with (never its contents), for "profile changed"
    signed_profile_mtime_ns: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    signed_profile_size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    # bundle ID the signed file carries (None = not signed, or signed before this column existed: the app's bundle_id)
    signed_bundle_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # the file came from an admin's upload, also after a source took the version over. None (before 0.5.0): see is_upload
    uploaded: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    app: Mapped[App] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("app_id", "version", "build_version", name="uq_app_version"),)

    @property
    def is_upload(self) -> bool:
        return self.uploaded if self.uploaded is not None else self.download_url is None


class SignJob(Base):
    __tablename__ = "sign_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    target_version_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    log: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # queued by source automation: "sign" or "publish" (publish once signed); None = by an admin
    auto: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DeviceClaim(Base):
    """Admin assignment of an unowned device to an email that has not logged in yet."""
    __tablename__ = "device_claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), unique=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Install(Base):
    """What the store last delivered of an app to a registered device (docs/api-contract.md › Installs)."""
    __tablename__ = "installs"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id", ondelete="CASCADE"))
    version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("app_versions.id", ondelete="SET NULL"), nullable=True)
    signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # what app sync read from the device, for versions the store doesn't have
    found_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    found_build: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    installed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("device_id", "app_id", name="uq_install_device_app"),)


class MdmEnrollment(Base):
    """An app sync profile (docs/api-contract.md › App sync). Only an HMAC of its URL token is stored."""
    __tablename__ = "mdm_enrollments"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    device_id: Mapped[Optional[int]] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=True, index=True)
    push_token: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    push_magic: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    command_uuid: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)  # asked, not answered yet
    next_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    last_push_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppleState(Base):
    """Single row (id=1): what the App Store Connect automation created last."""
    __tablename__ = "apple_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    cert_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cert_serial: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    cert_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    profile_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    profile_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    profile_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    profile_device_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class SigningState(Base):
    """Single row (id=1): operator-entered expiry dates and which expiry notifications were sent."""
    __tablename__ = "signing_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    cert_manual_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    profile_manual_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # the date the last notification was about, and the lowest threshold sent for it (days; 0 = expired)
    cert_notified_for: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cert_notified_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    profile_notified_for: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    profile_notified_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # added in 0.6: the MDM push certificate of app sync
    push_manual_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    push_notified_for: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    push_notified_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("app_id", "user_id", name="uq_review_app_user"),)


class IssueReport(Base):
    __tablename__ = "issue_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    admin_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
