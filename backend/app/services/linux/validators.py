"""
Strict validation for every user-controlled value that ends up in a file
path, a URL or an argument of an external tool (gpg, createrepo_c, ...).

Nothing validated here is ever interpolated into a shell string: external
tools are always invoked with an argument list (no shell=True).
"""
import os
import re
from pathlib import Path
from typing import Iterable, List

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
CODENAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
COMPONENT_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,63}$")
APT_ARCH_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
RPM_ARCH_RE = re.compile(r"^[A-Za-z0-9_]{1,32}$")
EL_VERSION_RE = re.compile(r"^[0-9]{1,3}(?:\.[0-9]{1,3})?$")

# Package fields (taken from inside the uploaded package) that become path parts
DEB_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{0,254}$")
DEB_VERSION_RE = re.compile(r"^(?:[0-9]+:)?[0-9A-Za-z][0-9A-Za-z.+~:-]{0,254}$")
RPM_NAME_RE = re.compile(r"^[A-Za-z0-9_+][A-Za-z0-9._+-]{0,254}$")
RPM_VERSION_RE = re.compile(r"^[A-Za-z0-9._+~^]{1,255}$")
RPM_EPOCH_RE = re.compile(r"^[0-9]{1,10}$")

KNOWN_APT_ARCHES = {
    "all", "amd64", "arm64", "armhf", "armel", "i386", "ppc64el", "s390x",
    "riscv64", "mips64el", "loong64",
}
KNOWN_RPM_ARCHES = {
    "x86_64", "aarch64", "noarch", "i686", "ppc64le", "s390x", "armv7hl", "riscv64", "src",
}


class ValidationError(ValueError):
    """Raised when an input value is not safe or not acceptable."""


def _check(value: str, regex: re.Pattern, what: str) -> str:
    if not isinstance(value, str) or not regex.fullmatch(value):
        raise ValidationError(f"Invalid {what}: {value!r}")
    if ".." in value:
        raise ValidationError(f"Invalid {what}: {value!r}")
    return value


def validate_slug(value: str) -> str:
    return _check(value, SLUG_RE, "slug (lowercase letters, digits and '-', max 64 chars)")


def validate_codename(value: str) -> str:
    return _check(value, CODENAME_RE, "distribution/codename")


def validate_component(value: str) -> str:
    _check(value, COMPONENT_RE, "component")
    if value.startswith("/") or value.endswith("/") or "//" in value:
        raise ValidationError(f"Invalid component: {value!r}")
    return value


def validate_apt_arch(value: str) -> str:
    return _check(value, APT_ARCH_RE, "APT architecture")


def validate_rpm_arch(value: str) -> str:
    return _check(value, RPM_ARCH_RE, "RPM architecture")


def validate_el_version(value: str) -> str:
    return _check(value, EL_VERSION_RE, "EL version")


def validate_upload_filename(value: str) -> str:
    """
    Accept any plain basename ending in .deb / .rpm (spaces, unicode, brackets
    are fine: e.g. "ExpanDrive v2026.12.11.deb"). The client filename is only
    used to check the extension; packages are stored under a canonical name
    built from their validated metadata, never under this name.
    """
    if not value or len(value) > 255:
        raise ValidationError(f"Invalid upload filename: {value!r}")
    if "/" in value or "\\" in value or value in (".", "..") or value.startswith("."):
        raise ValidationError(f"Invalid upload filename: {value!r}")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValidationError(f"Invalid upload filename: {value!r}")
    if not value.lower().endswith((".deb", ".rpm")):
        raise ValidationError(f"Invalid upload filename (.deb or .rpm): {value!r}")
    return value


def validate_list(values: Iterable[str], validator, what: str) -> List[str]:
    out: List[str] = []
    for v in values or []:
        v = validator(str(v).strip())
        if v not in out:
            out.append(v)
    if not out:
        raise ValidationError(f"At least one {what} is required")
    return out


def safe_join(root: Path, *parts: str) -> Path:
    """
    Join `parts` under `root` and guarantee the result stays inside `root`.
    Rejects absolute parts, '..' segments, NUL bytes and hidden segments
    (internal staging / lock files start with '.').
    """
    root_resolved = root.resolve()
    segments: List[str] = []
    for part in parts:
        if part is None:
            continue
        if "\x00" in part or "\\" in part:
            raise ValidationError("Invalid path")
        for seg in part.split("/"):
            if seg in ("", "."):
                continue
            if seg == ".." or seg.startswith("."):
                raise ValidationError("Invalid path")
            segments.append(seg)
    target = root_resolved.joinpath(*segments).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise ValidationError("Path escapes repository root")
    return target
