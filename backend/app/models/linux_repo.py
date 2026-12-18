"""
Linux package repositories (APT / YUM-DNF) and GPG signing keys.

These live in their own tables, independent of the generic `repositories`
table used by the Maven / NPM / Docker / PyPI engines, because they carry
OS-specific layout settings (codename, components, architectures, EL version)
and an asynchronous metadata indexing status.
"""
import enum
import datetime
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Enum, JSON, BigInteger, Text,
    ForeignKey, Index,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class LinuxRepoType(str, enum.Enum):
    """Repository flavours. Add APK / PACMAN here and register an indexer."""
    APT = "apt"
    YUM = "yum"


class RepoVisibility(str, enum.Enum):
    PUBLIC = "public"
    PRIVATE = "private"


class IndexStatus(str, enum.Enum):
    IDLE = "idle"
    INDEXING = "indexing"
    READY = "ready"
    ERROR = "error"


class GpgKeyAlgorithm(str, enum.Enum):
    RSA4096 = "rsa4096"
    RSA3072 = "rsa3072"
    ED25519 = "ed25519"
    IMPORTED = "imported"


class GpgKey(Base):
    __tablename__ = "gpg_keys"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, index=True, nullable=False)
    fingerprint = Column(String(64), unique=True, index=True, nullable=False)
    uid = Column(String(255), nullable=False, default="")
    algorithm = Column(String(32), nullable=False, default=GpgKeyAlgorithm.ED25519.value)
    public_key = Column(Text, nullable=False)
    # Armored secret key, encrypted at rest (Fernet). Never returned by the API.
    private_key_encrypted = Column(Text, nullable=False)
    passphrase_encrypted = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)


class LinuxRepository(Base):
    __tablename__ = "linux_repositories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    slug = Column(String(64), unique=True, index=True, nullable=False)
    description = Column(String(512), default="", nullable=False)
    repo_type = Column(Enum(LinuxRepoType, native_enum=False, length=16), nullable=False)
    visibility = Column(Enum(RepoVisibility, native_enum=False, length=16), default=RepoVisibility.PUBLIC, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)

    # APT settings
    distribution = Column(String(64), nullable=True)      # codename, e.g. noble / bookworm
    components = Column(JSON, default=list)                # e.g. ["main"]
    architectures = Column(JSON, default=list)             # APT: amd64/arm64/all; YUM: x86_64/aarch64/noarch

    # YUM/DNF settings
    el_version = Column(String(16), nullable=True)         # e.g. "9"

    # Retention: keep at most N versions of each package (per name/arch[/component]); null = unlimited
    retention_max_versions = Column(Integer, nullable=True)

    gpg_key_id = Column(Integer, ForeignKey("gpg_keys.id", ondelete="SET NULL"), nullable=True)
    gpg_key = relationship("GpgKey", lazy="joined")

    # Metadata indexing status
    index_status = Column(Enum(IndexStatus, native_enum=False, length=16), default=IndexStatus.IDLE, nullable=False)
    index_log = Column(Text, nullable=True)
    last_indexed_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class LinuxPackage(Base):
    __tablename__ = "linux_packages"

    id = Column(Integer, primary_key=True, index=True)
    repo_id = Column(Integer, ForeignKey("linux_repositories.id", ondelete="CASCADE"), index=True, nullable=False)

    name = Column(String(255), index=True, nullable=False)
    epoch = Column(String(16), nullable=True)
    version = Column(String(255), nullable=False)          # upstream version (APT: full version incl. revision)
    release = Column(String(255), nullable=True)           # RPM release
    arch = Column(String(32), nullable=False)
    component = Column(String(64), nullable=True)          # APT only

    filename = Column(String(512), nullable=False)
    rel_path = Column(String(1024), nullable=False)        # path relative to repo root, e.g. pool/main/h/hello/hello_1.0_amd64.deb
    size_bytes = Column(BigInteger, default=0, nullable=False)
    sha256 = Column(String(64), nullable=False)
    sha1 = Column(String(40), nullable=True)
    md5 = Column(String(32), nullable=True)

    maintainer = Column(String(512), nullable=True)
    summary = Column(String(1024), nullable=True)
    description = Column(Text, nullable=True)
    control = Column(Text, nullable=True)                  # APT: raw control paragraph used for Packages index

    uploaded_by = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("idx_linux_pkg_repo_path", "repo_id", "rel_path", unique=True),
    )

    @property
    def full_version(self) -> str:
        v = self.version
        if self.release:
            v = f"{v}-{self.release}"
        if self.epoch and self.epoch not in ("0", "") and self.release:
            v = f"{self.epoch}:{v}"
        return v
