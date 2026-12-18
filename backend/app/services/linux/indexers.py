"""
Metadata generators for each Linux repository flavour.

APT  : dists/<codename>/<component>/binary-<arch>/Packages{,.gz,.xz} + Release,
       signed into InRelease (clearsign) and Release.gpg (detached).
       Packages stanzas are generated natively from the control data stored at
       upload time (equivalent to dpkg-scanpackages / apt-ftparchive output).
YUM  : repodata/ (repomd.xml, primary, filelists, other) via `createrepo_c`,
       signed into repodata/repomd.xml.asc.

To add another format (Alpine apk, Arch pacman) implement `BaseIndexer`
and register it in INDEXERS.
"""
import asyncio
import datetime
import gzip
import hashlib
import lzma
import os
import shutil
from email.utils import format_datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from app.core.config import settings
from app.models.linux_repo import LinuxPackage, LinuxRepository, LinuxRepoType
from app.services.linux.gpg import Signer


class IndexError_(RuntimeError):
    pass


class BaseIndexer:
    repo_type: LinuxRepoType

    async def build(self, repo: LinuxRepository, root: Path, packages: Sequence[LinuxPackage],
                    signer: Optional[Signer], log: List[str]) -> None:
        raise NotImplementedError


# ------------------------------------------------------------------- APT ----

def _hashes(data: bytes) -> Dict[str, str]:
    return {
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha512": hashlib.sha512(data).hexdigest(),
    }


def build_packages_stanza(pkg: LinuxPackage) -> str:
    control = (pkg.control or "").strip("\n")
    if not control:
        control = f"Package: {pkg.name}\nVersion: {pkg.version}\nArchitecture: {pkg.arch}"
    return (
        f"{control}\n"
        f"Filename: {pkg.rel_path}\n"
        f"Size: {pkg.size_bytes}\n"
        f"MD5sum: {pkg.md5}\n"
        f"SHA1: {pkg.sha1}\n"
        f"SHA256: {pkg.sha256}\n"
    )


def apt_index_arches(repo: LinuxRepository) -> List[str]:
    arches = [a for a in (repo.architectures or []) if a != "all"]
    return arches or ["all"]


class AptIndexer(BaseIndexer):
    repo_type = LinuxRepoType.APT

    def render(self, repo: LinuxRepository, packages: Sequence[LinuxPackage], now: Optional[datetime.datetime] = None) -> Dict[str, bytes]:
        """Return {path relative to dists/<codename>/ : content}. Pure function (unit-tested)."""
        now = now or datetime.datetime.now(datetime.timezone.utc)
        codename = repo.distribution
        components = list(repo.components or ["main"])
        arches = apt_index_arches(repo)
        files: Dict[str, bytes] = {}

        sorted_pkgs = sorted(packages, key=lambda p: (p.name, p.version, p.arch, p.rel_path))
        for comp in components:
            for arch in arches:
                stanzas = [
                    build_packages_stanza(p) for p in sorted_pkgs
                    if (p.component or components[0]) == comp and (p.arch == arch or p.arch == "all")
                ]
                content = "\n".join(stanzas).encode("utf-8")
                base = f"{comp}/binary-{arch}"
                files[f"{base}/Packages"] = content
                files[f"{base}/Packages.gz"] = gzip.compress(content, mtime=0)
                files[f"{base}/Packages.xz"] = lzma.compress(content)
                files[f"{base}/Release"] = (
                    f"Archive: {codename}\nComponent: {comp}\nOrigin: {settings.PROJECT_NAME}\n"
                    f"Label: {repo.name}\nArchitecture: {arch}\n"
                ).encode("utf-8")

        # Top-level Release
        entries = sorted(files.items())
        lines = [
            f"Origin: {settings.PROJECT_NAME}",
            f"Label: {repo.name}",
            f"Suite: {codename}",
            f"Codename: {codename}",
            f"Date: {format_datetime(now, usegmt=True)}",
            f"Architectures: {' '.join(a for a in (repo.architectures or arches))}",
            f"Components: {' '.join(components)}",
            f"Description: {(repo.description or repo.name).splitlines()[0][:200]}",
            "Acquire-By-Hash: no",
        ]
        digests = {k: _hashes(v) for k, v in entries}
        for header, key in (("MD5Sum", "md5"), ("SHA1", "sha1"), ("SHA256", "sha256"), ("SHA512", "sha512")):
            lines.append(f"{header}:")
            for path, content in entries:
                lines.append(f" {digests[path][key]} {len(content):>16} {path}")
        files["Release"] = ("\n".join(lines) + "\n").encode("utf-8")
        return files

    async def build(self, repo, root, packages, signer, log):
        files = self.render(repo, packages)
        dists_root = root / "dists"
        staging = root / f".dists-staging-{os.getpid()}"
        if staging.exists():
            shutil.rmtree(staging)
        target = staging / repo.distribution
        for rel, content in files.items():
            p = target / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
        log.append(f"Generated {len(files)} index files for {repo.distribution} "
                   f"({len(packages)} packages, components={repo.components}, arches={apt_index_arches(repo)})")

        if signer:
            await signer.clearsign(target / "Release", target / "InRelease")
            await signer.detach_sign(target / "Release", target / "Release.gpg", armor=True)
            log.append(f"Signed Release -> InRelease, Release.gpg with key {signer.fingerprint[-16:]}")
        else:
            log.append("No GPG key attached: metadata is unsigned (clients need [trusted=yes])")

        # Swap the new dists tree in place
        old = root / f".dists-old-{os.getpid()}"
        if old.exists():
            shutil.rmtree(old)
        if dists_root.exists():
            os.rename(dists_root, old)
        os.rename(staging, dists_root)
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)


# ------------------------------------------------------------------- YUM ----

class YumIndexer(BaseIndexer):
    repo_type = LinuxRepoType.YUM

    def command(self, root: Path) -> List[str]:
        return [
            settings.CREATEREPO_BINARY,
            "--checksum", "sha256",
            "--general-compress-type", "gz",
            "--no-database",
            "--workers", "2",
            "--excludes", ".*",
            str(root),
        ]

    async def build(self, repo, root, packages, signer, log):
        (root / "Packages").mkdir(parents=True, exist_ok=True)
        cmd = self.command(root)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            raise IndexError_(f"'{settings.CREATEREPO_BINARY}' is not installed (apt-get install createrepo-c)")
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=settings.LINUX_INDEX_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise IndexError_("createrepo_c timed out")
        output = (out + err).decode("utf-8", "replace").strip()
        if proc.returncode != 0:
            raise IndexError_(f"createrepo_c failed ({proc.returncode}): {output[-2000:]}")
        log.append(f"createrepo_c indexed {len(packages)} packages")
        if output:
            log.append(output[-1000:])

        repomd = root / "repodata" / "repomd.xml"
        asc = root / "repodata" / "repomd.xml.asc"
        if signer:
            tmp = root / "repodata" / ".repomd.xml.asc.tmp"
            await signer.detach_sign(repomd, tmp, armor=True)
            os.replace(tmp, asc)
            log.append(f"Signed repodata/repomd.xml -> repomd.xml.asc with key {signer.fingerprint[-16:]}")
        else:
            if asc.exists():
                asc.unlink()
            log.append("No GPG key attached: repomd.xml is unsigned (set repo_gpgcheck=0)")


INDEXERS: Dict[LinuxRepoType, BaseIndexer] = {
    LinuxRepoType.APT: AptIndexer(),
    LinuxRepoType.YUM: YumIndexer(),
}
