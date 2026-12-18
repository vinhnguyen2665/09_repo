import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.linux_repo import IndexStatus, LinuxRepoType, RepoVisibility
from app.services.linux import validators as v


def _wrap(fn, value):
    try:
        return fn(value)
    except v.ValidationError as exc:
        raise ValueError(str(exc))


# ---------------------------------------------------------------- GPG keys --

class GpgKeyGenerate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    owner_name: str = Field("Zero9Repo Signing Key", max_length=128)
    owner_email: str = Field("repo@zero9repo.local", max_length=255)
    algorithm: str = Field("ed25519", pattern=r"^(ed25519|rsa4096|rsa3072)$")
    expire: str = Field("0", description="0 = never, or e.g. 2y / 365d")


class GpgKeyImport(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    private_key: str = Field(..., min_length=64)
    passphrase: Optional[str] = None


class GpgKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    fingerprint: str
    uid: str
    algorithm: str
    public_key: str
    created_at: datetime.datetime
    expires_at: Optional[datetime.datetime] = None
    used_by: List[str] = []


# ------------------------------------------------------------ repositories --

class LinuxRepoBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: Optional[str] = Field("", max_length=512)
    visibility: RepoVisibility = RepoVisibility.PUBLIC
    enabled: bool = True
    distribution: Optional[str] = None
    components: Optional[List[str]] = None
    architectures: Optional[List[str]] = None
    el_version: Optional[str] = None
    retention_max_versions: Optional[int] = Field(None, ge=1, le=1000)
    gpg_key_id: Optional[int] = None


class LinuxRepoCreate(LinuxRepoBase):
    slug: str
    repo_type: LinuxRepoType

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        return _wrap(v.validate_slug, value)

    @model_validator(mode="after")
    def _type_specific(self) -> "LinuxRepoCreate":
        if self.repo_type == LinuxRepoType.APT:
            self.distribution = _wrap(v.validate_codename, self.distribution or "stable")
            self.components = _wrap(lambda x: v.validate_list(x, v.validate_component, "component"), self.components or ["main"])
            self.architectures = _wrap(lambda x: v.validate_list(x, v.validate_apt_arch, "architecture"), self.architectures or ["amd64", "arm64", "all"])
            self.el_version = None
        else:
            self.el_version = _wrap(v.validate_el_version, self.el_version or "9")
            self.architectures = _wrap(lambda x: v.validate_list(x, v.validate_rpm_arch, "architecture"), self.architectures or ["x86_64", "aarch64", "noarch"])
            self.distribution = None
            self.components = []
        return self


class LinuxRepoUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=128)
    description: Optional[str] = Field(None, max_length=512)
    visibility: Optional[RepoVisibility] = None
    enabled: Optional[bool] = None
    distribution: Optional[str] = None
    components: Optional[List[str]] = None
    architectures: Optional[List[str]] = None
    el_version: Optional[str] = None
    retention_max_versions: Optional[int] = Field(None, ge=0, le=1000, description="0 disables retention")
    gpg_key_id: Optional[int] = Field(None, description="0 detaches the key")


class LinuxRepoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str
    repo_type: LinuxRepoType
    visibility: RepoVisibility
    enabled: bool
    distribution: Optional[str] = None
    components: List[str] = []
    architectures: List[str] = []
    el_version: Optional[str] = None
    retention_max_versions: Optional[int] = None
    gpg_key_id: Optional[int] = None
    gpg_key_name: Optional[str] = None
    gpg_fingerprint: Optional[str] = None
    index_status: IndexStatus
    index_log: Optional[str] = None
    last_indexed_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    repo_url: Optional[str] = None
    package_count: int = 0
    total_size_bytes: int = 0


# ----------------------------------------------------------------- packages --

class LinuxPackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    repo_id: int
    name: str
    epoch: Optional[str] = None
    version: str
    release: Optional[str] = None
    full_version: str
    arch: str
    component: Optional[str] = None
    filename: str
    rel_path: str
    size_bytes: int
    sha256: str
    maintainer: Optional[str] = None
    summary: Optional[str] = None
    description: Optional[str] = None
    uploaded_by: Optional[str] = None
    created_at: datetime.datetime
    download_url: Optional[str] = None


class PackageUploadResult(BaseModel):
    package: LinuxPackageOut
    removed_by_retention: List[LinuxPackageOut] = []
    index_status: IndexStatus


class ClientSnippet(BaseModel):
    id: str
    title: str
    language: str
    content: str
    description: str = ""
