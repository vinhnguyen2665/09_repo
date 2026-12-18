"""
Metadata extraction for .deb and .rpm files.

Pure-Python parsers are used first (no external tool, no shell), with a
fallback to `dpkg-deb` for control archives compressed with zstd. Every
value read from inside a package is validated before it is used to build
a storage path.
"""
import asyncio
import hashlib
import io
import os
import struct
import subprocess
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.core.config import settings
from app.services.linux import validators as v

MAX_CONTROL_SIZE = 16 * 1024 * 1024
MAX_RPM_HEADER = 64 * 1024 * 1024


class PackageParseError(ValueError):
    pass


@dataclass
class ParsedPackage:
    kind: str                                  # "deb" | "rpm"
    name: str
    version: str                               # deb: full version (epoch:upstream-revision); rpm: version
    arch: str
    epoch: Optional[str] = None
    release: Optional[str] = None
    maintainer: Optional[str] = None
    summary: Optional[str] = None
    description: Optional[str] = None
    control_text: Optional[str] = None         # deb control paragraph (normalised)
    fields: Dict[str, str] = field(default_factory=dict)
    size_bytes: int = 0
    sha256: str = ""
    sha1: str = ""
    md5: str = ""

    @property
    def canonical_filename(self) -> str:
        if self.kind == "deb":
            ver = self.version.split(":", 1)[1] if ":" in self.version else self.version
            return f"{self.name}_{ver}_{self.arch}.deb"
        return f"{self.name}-{self.version}-{self.release}.{self.arch}.rpm"


def file_hashes(path: Path) -> Tuple[int, str, str, str]:
    sha256, sha1, md5 = hashlib.sha256(), hashlib.sha1(), hashlib.md5()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            size += len(chunk)
            sha256.update(chunk)
            sha1.update(chunk)
            md5.update(chunk)
    return size, sha256.hexdigest(), sha1.hexdigest(), md5.hexdigest()


# ----------------------------------------------------------------- .deb -----

def _iter_ar_members(f) -> List[Tuple[str, int, int]]:
    """Return [(name, offset, size)] of an `ar` archive."""
    if f.read(8) != b"!<arch>\n":
        raise PackageParseError("Not a Debian package (missing ar header)")
    members = []
    while True:
        hdr = f.read(60)
        if not hdr:
            break
        if len(hdr) < 60 or hdr[58:60] != b"`\n":
            raise PackageParseError("Corrupted ar archive")
        name = hdr[0:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(hdr[48:58].decode("ascii").strip())
        except ValueError:
            raise PackageParseError("Corrupted ar member size")
        offset = f.tell()
        members.append((name, offset, size))
        f.seek(size + (size % 2), os.SEEK_CUR)
    return members


def parse_control_paragraph(text: str) -> Tuple[Dict[str, str], List[str]]:
    """Parse a deb822 paragraph. Returns (fields, ordered_field_names)."""
    fields: Dict[str, str] = {}
    order: List[str] = []
    current: Optional[str] = None
    for line in text.splitlines():
        if not line.strip():
            if fields:
                break
            continue
        if line[0] in " \t":
            if current is None:
                raise PackageParseError("Malformed control file (continuation without field)")
            fields[current] += "\n" + line
            continue
        if ":" not in line:
            raise PackageParseError(f"Malformed control line: {line[:80]!r}")
        key, value = line.split(":", 1)
        key = key.strip()
        if not key or any(c.isspace() for c in key):
            raise PackageParseError(f"Malformed control field name: {key!r}")
        current = key
        if key not in fields:
            order.append(key)
        fields[key] = value.strip()
    return fields, order


def _extract_control_from_tar(data: bytes) -> str:
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name in ("./control", "control"):
                    if member.size > MAX_CONTROL_SIZE:
                        raise PackageParseError("control file too large")
                    fh = tf.extractfile(member)
                    return fh.read().decode("utf-8", "replace") if fh else ""
    except tarfile.TarError as exc:
        raise PackageParseError(f"Invalid control archive: {exc}")
    raise PackageParseError("control file not found in control archive")


def _dpkg_deb_control(path: Path) -> str:
    """Fallback for zstd-compressed control archives (Ubuntu >= 21.10)."""
    try:
        res = subprocess.run(
            [settings.DPKG_DEB_BINARY, "--field", "--", str(path)],
            capture_output=True, timeout=60, check=False,
        )
    except FileNotFoundError:
        raise PackageParseError("control.tar.zst requires dpkg-deb, which is not installed")
    if res.returncode != 0:
        raise PackageParseError(f"dpkg-deb failed: {res.stderr.decode('utf-8', 'replace')[:300]}")
    return res.stdout.decode("utf-8", "replace")


def parse_deb(path: Path) -> ParsedPackage:
    with open(path, "rb") as f:
        members = _iter_ar_members(f)
        names = [m[0] for m in members]
        if not names or names[0] != "debian-binary":
            raise PackageParseError("Not a Debian binary package (debian-binary missing)")
        control_member = next((m for m in members if m[0].startswith("control.tar")), None)
        if not control_member:
            raise PackageParseError("control.tar.* not found")
        name, offset, size = control_member
        if size > MAX_CONTROL_SIZE:
            raise PackageParseError("control archive too large")
        if name.endswith(".zst"):
            control_text = _dpkg_deb_control(path)
        else:
            f.seek(offset)
            control_text = _extract_control_from_tar(f.read(size))

    fields, order = parse_control_paragraph(control_text)
    for required in ("Package", "Version", "Architecture"):
        if not fields.get(required):
            raise PackageParseError(f"control file is missing '{required}'")

    pkg_name = fields["Package"].strip()
    version = fields["Version"].strip()
    arch = fields["Architecture"].strip()
    try:
        v._check(pkg_name, v.DEB_NAME_RE, "package name")
        v._check(version, v.DEB_VERSION_RE, "package version")
        v.validate_apt_arch(arch)
    except v.ValidationError as exc:
        raise PackageParseError(str(exc))

    # Normalised control paragraph without fields that Packages generation owns
    skip = {"Filename", "Size", "MD5sum", "SHA1", "SHA256", "SHA512", "Status"}
    lines = []
    for key in order:
        if key in skip:
            continue
        lines.append(f"{key}: {fields[key]}" if not fields[key].startswith("\n") else f"{key}:{fields[key]}")
    control_norm = "\n".join(lines)

    desc = fields.get("Description", "")
    summary, _, long_desc = desc.partition("\n")
    long_desc = "\n".join(l[1:] if l.startswith(" ") else l for l in long_desc.splitlines())
    long_desc = "\n".join("" if l.strip() == "." else l for l in long_desc.splitlines())

    size, sha256, sha1, md5 = file_hashes(path)
    return ParsedPackage(
        kind="deb",
        name=pkg_name,
        version=version,
        arch=arch,
        maintainer=fields.get("Maintainer"),
        summary=summary.strip() or None,
        description=long_desc.strip() or None,
        control_text=control_norm,
        fields=fields,
        size_bytes=size, sha256=sha256, sha1=sha1, md5=md5,
    )


# ----------------------------------------------------------------- .rpm -----

RPM_LEAD_MAGIC = b"\xed\xab\xee\xdb"
RPM_HEADER_MAGIC = b"\x8e\xad\xe8\x01"

RPMTAG_NAME = 1000
RPMTAG_VERSION = 1001
RPMTAG_RELEASE = 1002
RPMTAG_EPOCH = 1003
RPMTAG_SUMMARY = 1004
RPMTAG_DESCRIPTION = 1005
RPMTAG_VENDOR = 1011
RPMTAG_PACKAGER = 1015
RPMTAG_ARCH = 1022
RPMTAG_SOURCERPM = 1044

RPM_INT32 = 4
RPM_STRING = 6
RPM_STRING_ARRAY = 8
RPM_I18NSTRING = 9


def _read_rpm_header(f) -> Dict[int, object]:
    intro = f.read(16)
    if len(intro) < 16 or intro[:4] != RPM_HEADER_MAGIC:
        raise PackageParseError("Invalid RPM header magic")
    nindex, hsize = struct.unpack(">II", intro[8:16])
    if nindex > 100000 or hsize > MAX_RPM_HEADER:
        raise PackageParseError("RPM header too large")
    index = f.read(nindex * 16)
    store = f.read(hsize)
    if len(index) < nindex * 16 or len(store) < hsize:
        raise PackageParseError("Truncated RPM header")

    tags: Dict[int, object] = {}
    for n in range(nindex):
        tag, typ, offset, count = struct.unpack(">IIII", index[n * 16:(n + 1) * 16])
        if offset >= hsize and count:
            continue
        if typ in (RPM_STRING, RPM_I18NSTRING, RPM_STRING_ARRAY):
            strings = []
            pos = offset
            for _ in range(count if typ != RPM_STRING else 1):
                end = store.find(b"\x00", pos)
                if end < 0:
                    break
                strings.append(store[pos:end].decode("utf-8", "replace"))
                pos = end + 1
            tags[tag] = strings[0] if typ in (RPM_STRING, RPM_I18NSTRING) and strings else strings
        elif typ == RPM_INT32 and count >= 1 and offset + 4 <= hsize:
            tags[tag] = struct.unpack(">I", store[offset:offset + 4])[0]
    return tags


def parse_rpm_header(f) -> Dict[int, object]:
    lead = f.read(96)
    if len(lead) < 96 or lead[:4] != RPM_LEAD_MAGIC:
        raise PackageParseError("Not an RPM package (bad lead magic)")
    # Signature header, padded to an 8-byte boundary
    sig_start = f.tell()
    intro = f.read(16)
    if len(intro) < 16 or intro[:4] != RPM_HEADER_MAGIC:
        raise PackageParseError("Invalid RPM signature header")
    nindex, hsize = struct.unpack(">II", intro[8:16])
    if nindex > 100000 or hsize > MAX_RPM_HEADER:
        raise PackageParseError("RPM signature header too large")
    sig_len = 16 + nindex * 16 + hsize
    sig_len += (8 - (sig_len % 8)) % 8
    f.seek(sig_start + sig_len)
    return _read_rpm_header(f)


def parse_rpm(path: Path) -> ParsedPackage:
    with open(path, "rb") as f:
        tags = parse_rpm_header(f)

    name = tags.get(RPMTAG_NAME)
    version = tags.get(RPMTAG_VERSION)
    release = tags.get(RPMTAG_RELEASE)
    arch = tags.get(RPMTAG_ARCH)
    if not all(isinstance(x, str) and x for x in (name, version, release, arch)):
        raise PackageParseError("RPM header is missing name/version/release/arch")
    if RPMTAG_SOURCERPM not in tags:
        arch = "src"   # source packages carry no SOURCERPM tag
    epoch = tags.get(RPMTAG_EPOCH)
    epoch_str = str(epoch) if isinstance(epoch, int) else None

    try:
        v._check(name, v.RPM_NAME_RE, "package name")
        v._check(version, v.RPM_VERSION_RE, "package version")
        v._check(release, v.RPM_VERSION_RE, "package release")
        v.validate_rpm_arch(arch)
        if epoch_str:
            v._check(epoch_str, v.RPM_EPOCH_RE, "epoch")
    except v.ValidationError as exc:
        raise PackageParseError(str(exc))

    size, sha256, sha1, md5 = file_hashes(path)
    packager = tags.get(RPMTAG_PACKAGER) or tags.get(RPMTAG_VENDOR)
    return ParsedPackage(
        kind="rpm",
        name=name,
        version=version,
        release=release,
        epoch=epoch_str,
        arch=arch,
        maintainer=packager if isinstance(packager, str) else None,
        summary=tags.get(RPMTAG_SUMMARY) if isinstance(tags.get(RPMTAG_SUMMARY), str) else None,
        description=tags.get(RPMTAG_DESCRIPTION) if isinstance(tags.get(RPMTAG_DESCRIPTION), str) else None,
        size_bytes=size, sha256=sha256, sha1=sha1, md5=md5,
    )


def parse_package(path: Path, kind: str) -> ParsedPackage:
    if kind == "deb":
        return parse_deb(path)
    if kind == "rpm":
        return parse_rpm(path)
    raise PackageParseError(f"Unsupported package kind '{kind}'")


async def parse_package_async(path: Path, kind: str) -> ParsedPackage:
    return await asyncio.to_thread(parse_package, path, kind)
