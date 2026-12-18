"""
Linux repository service: on-disk layout, per-repository locking, package
ingestion / removal, retention policy and the background metadata indexer.

Disk layout (under LINUX_REPO_DIR):

    apt/<slug>/pool/<component>/<prefix>/<name>/<name>_<version>_<arch>.deb
    apt/<slug>/dists/<codename>/{Release,InRelease,Release.gpg}
    apt/<slug>/dists/<codename>/<component>/binary-<arch>/Packages{,.gz,.xz}
    yum/<slug>/Packages/<x>/<name>-<version>-<release>.<arch>.rpm
    yum/<slug>/repodata/{repomd.xml,repomd.xml.asc,*-primary.xml.gz,...}
    .locks/<repo_id>.lock
"""
import asyncio
import datetime
import logging
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.models.linux_repo import (
    IndexStatus, LinuxPackage, LinuxRepoType, LinuxRepository,
)
from app.services.linux import validators as v
from app.services.linux.gpg import signer_for
from app.services.linux.indexers import INDEXERS
from app.services.linux.package_parser import (
    PackageParseError, ParsedPackage, parse_package_async,
)
from app.services.linux.versions import deb_version_key, rpm_evr_key

try:  # POSIX advisory locks (cross-process); unavailable on Windows
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

logger = logging.getLogger("zero9repo.linux")

PACKAGE_EXT = {LinuxRepoType.APT: "deb", LinuxRepoType.YUM: "rpm"}


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def pool_prefix(name: str) -> str:
    return name[:4] if name.startswith("lib") and len(name) > 3 else name[0]


class LinuxRepoService:
    def __init__(self) -> None:
        self._loop = None
        self._locks: Dict[int, asyncio.Lock] = {}
        self._tasks: Dict[int, asyncio.Task] = {}
        self._dirty: Set[int] = set()

    # ------------------------------------------------------------ paths --

    @property
    def base_dir(self) -> Path:
        return settings.LINUX_REPO_DIR.resolve()

    def repo_root(self, repo: LinuxRepository) -> Path:
        v.validate_slug(repo.slug)
        return v.safe_join(self.base_dir, repo.repo_type.value, repo.slug)

    def package_rel_path(self, repo: LinuxRepository, parsed: ParsedPackage, component: Optional[str]) -> str:
        if repo.repo_type == LinuxRepoType.APT:
            return f"pool/{component}/{pool_prefix(parsed.name)}/{parsed.name}/{parsed.canonical_filename}"
        return f"Packages/{parsed.name[0].lower()}/{parsed.canonical_filename}"

    # ---------------------------------------------------------- locking --

    def _reset_if_new_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if loop is not self._loop:
            self._loop = loop
            self._locks = {}
            self._tasks = {}
            self._dirty = set()

    @asynccontextmanager
    async def lock(self, repo_id: int) -> AsyncIterator[None]:
        """In-process asyncio lock + cross-process flock, keyed by repo id."""
        self._reset_if_new_loop()
        alock = self._locks.setdefault(repo_id, asyncio.Lock())
        async with alock:
            lock_dir = self.base_dir / ".locks"
            lock_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(lock_dir / f"{int(repo_id)}.lock", os.O_RDWR | os.O_CREAT, 0o644)
            try:
                if fcntl:
                    await asyncio.to_thread(fcntl.flock, fd, fcntl.LOCK_EX)
                yield
            finally:
                if fcntl:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    # --------------------------------------------------------- packages --

    async def add_package(
        self,
        db: AsyncSession,
        repo: LinuxRepository,
        tmp_path: Path,
        component: Optional[str] = None,
        overwrite: bool = False,
        username: Optional[str] = None,
    ) -> Tuple[LinuxPackage, List[LinuxPackage]]:
        """Validate, store and register an uploaded package. Returns (package, removed_by_retention)."""
        kind = PACKAGE_EXT[repo.repo_type]
        try:
            parsed = await parse_package_async(tmp_path, kind)
        except PackageParseError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid .{kind} package: {exc}")

        allowed = set(repo.architectures or [])
        if repo.repo_type == LinuxRepoType.APT:
            allowed.add("all")
            comps = list(repo.components or [])
            component = component or (comps[0] if comps else "main")
            try:
                v.validate_component(component)
            except v.ValidationError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            if component not in comps:
                raise HTTPException(status_code=400, detail=f"Component '{component}' is not configured for this repository ({', '.join(comps)})")
        else:
            allowed.add("noarch")
            component = None
        if parsed.arch not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Architecture '{parsed.arch}' is not enabled for this repository (allowed: {', '.join(sorted(allowed))})",
            )

        rel_path = self.package_rel_path(repo, parsed, component)
        root = self.repo_root(repo)
        dest = v.safe_join(root, rel_path)

        async with self.lock(repo.id):
            stmt = select(LinuxPackage).where(
                LinuxPackage.repo_id == repo.id,
                LinuxPackage.name == parsed.name,
                LinuxPackage.version == parsed.version,
                LinuxPackage.arch == parsed.arch,
            )
            if repo.repo_type == LinuxRepoType.APT:
                stmt = stmt.where(LinuxPackage.component == component)
            else:
                stmt = stmt.where(LinuxPackage.release == parsed.release)
            existing = list((await db.execute(stmt)).scalars().all())
            same_path = (await db.execute(select(LinuxPackage).where(
                LinuxPackage.repo_id == repo.id, LinuxPackage.rel_path == rel_path))).scalars().all()
            for p in same_path:
                if p not in existing:
                    existing.append(p)

            if existing and not overwrite:
                ex = existing[0]
                raise HTTPException(
                    status_code=409,
                    detail=f"{ex.name} {ex.full_version} ({ex.arch}) already exists in '{repo.slug}'. Re-upload with overwrite=true to replace it.",
                )
            for ex in existing:
                await self._remove_package_locked(db, repo, ex)

            dest.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.move, str(tmp_path), str(dest))
            os.chmod(dest, 0o644)

            pkg = LinuxPackage(
                repo_id=repo.id,
                name=parsed.name,
                epoch=parsed.epoch,
                version=parsed.version,
                release=parsed.release,
                arch=parsed.arch,
                component=component,
                filename=parsed.canonical_filename,
                rel_path=rel_path,
                size_bytes=parsed.size_bytes,
                sha256=parsed.sha256,
                sha1=parsed.sha1,
                md5=parsed.md5,
                maintainer=(parsed.maintainer or "")[:512] or None,
                summary=(parsed.summary or "")[:1024] or None,
                description=parsed.description,
                control=parsed.control_text,
                uploaded_by=username,
            )
            db.add(pkg)
            await db.flush()

            removed = await self._apply_retention_locked(db, repo, pkg)
            repo.index_status = IndexStatus.INDEXING
            await db.commit()
            await db.refresh(pkg)

        self.schedule_rebuild(repo.id)
        return pkg, removed

    async def _remove_package_locked(self, db: AsyncSession, repo: LinuxRepository, pkg: LinuxPackage) -> None:
        root = self.repo_root(repo)
        try:
            path = v.safe_join(root, pkg.rel_path)
            if path.is_file():
                path.unlink()
            # prune empty parent dirs inside pool/ or Packages/
            parent = path.parent
            while parent != root and root in parent.parents:
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent
        except v.ValidationError:
            logger.warning("Refusing to delete suspicious path %r", pkg.rel_path)
        await db.delete(pkg)
        await db.flush()

    async def delete_package(self, db: AsyncSession, repo: LinuxRepository, pkg: LinuxPackage) -> None:
        async with self.lock(repo.id):
            await self._remove_package_locked(db, repo, pkg)
            repo.index_status = IndexStatus.INDEXING
            await db.commit()
        self.schedule_rebuild(repo.id)

    async def _apply_retention_locked(self, db: AsyncSession, repo: LinuxRepository, pkg: LinuxPackage) -> List[LinuxPackage]:
        keep = repo.retention_max_versions
        if not keep or keep < 1:
            return []
        stmt = select(LinuxPackage).where(
            LinuxPackage.repo_id == repo.id,
            LinuxPackage.name == pkg.name,
            LinuxPackage.arch == pkg.arch,
        )
        if repo.repo_type == LinuxRepoType.APT:
            stmt = stmt.where(LinuxPackage.component == pkg.component)
        siblings = list((await db.execute(stmt)).scalars().all())
        if repo.repo_type == LinuxRepoType.APT:
            siblings.sort(key=lambda p: deb_version_key(p.version), reverse=True)
        else:
            siblings.sort(key=lambda p: rpm_evr_key((p.epoch, p.version, p.release)), reverse=True)
        removed = siblings[keep:]
        for old in removed:
            await self._remove_package_locked(db, repo, old)
        return removed

    async def enforce_retention_all(self, db: AsyncSession, repo: LinuxRepository) -> int:
        """Apply the retention policy to every package group (used when the policy changes)."""
        if not repo.retention_max_versions:
            return 0
        count = 0
        async with self.lock(repo.id):
            pkgs = (await db.execute(select(LinuxPackage).where(LinuxPackage.repo_id == repo.id))).scalars().all()
            seen = set()
            for p in pkgs:
                key = (p.name, p.arch, p.component)
                if key in seen:
                    continue
                seen.add(key)
                count += len(await self._apply_retention_locked(db, repo, p))
            await db.commit()
        if count:
            self.schedule_rebuild(repo.id)
        return count

    async def delete_repository_files(self, repo: LinuxRepository) -> None:
        async with self.lock(repo.id):
            root = self.repo_root(repo)
            if root.exists():
                await asyncio.to_thread(shutil.rmtree, root, True)

    # --------------------------------------------------------- indexing --

    def schedule_rebuild(self, repo_id: int) -> asyncio.Task:
        """Queue a metadata rebuild. Bursts of uploads are coalesced into one extra run."""
        self._reset_if_new_loop()
        self._dirty.add(repo_id)
        task = self._tasks.get(repo_id)
        if task and not task.done():
            return task
        task = asyncio.create_task(self._worker(repo_id))
        self._tasks[repo_id] = task
        return task

    async def _worker(self, repo_id: int) -> None:
        try:
            while repo_id in self._dirty:
                self._dirty.discard(repo_id)
                try:
                    await self.rebuild(repo_id)
                except Exception:  # never let the worker die silently
                    logger.exception("Linux repo %s: rebuild crashed", repo_id)
        finally:
            if self._tasks.get(repo_id) is asyncio.current_task():
                self._tasks.pop(repo_id, None)

    async def wait_for_index(self, repo_id: int) -> None:
        self._reset_if_new_loop()
        task = self._tasks.get(repo_id)
        if task:
            await asyncio.shield(task)

    async def rebuild(self, repo_id: int) -> IndexStatus:
        from app.core.database import AsyncSessionLocal

        async with self.lock(repo_id):
            async with AsyncSessionLocal() as db:
                repo = await db.get(LinuxRepository, repo_id)
                if not repo:
                    return IndexStatus.IDLE
                repo.index_status = IndexStatus.INDEXING
                await db.commit()

                packages = (await db.execute(
                    select(LinuxPackage).where(LinuxPackage.repo_id == repo_id)
                )).scalars().all()
                started = utc_now()
                log: List[str] = [f"[{started.isoformat(timespec='seconds')}] Rebuilding {repo.repo_type.value} metadata for '{repo.slug}'"]
                status = IndexStatus.READY
                try:
                    root = self.repo_root(repo)
                    root.mkdir(parents=True, exist_ok=True)
                    indexer = INDEXERS[repo.repo_type]
                    key = repo.gpg_key
                    if key:
                        private_key = decrypt_secret(key.private_key_encrypted)
                        passphrase = decrypt_secret(key.passphrase_encrypted)
                        async with signer_for(private_key, key.fingerprint, passphrase) as signer:
                            await indexer.build(repo, root, packages, signer, log)
                    else:
                        await indexer.build(repo, root, packages, None, log)
                    log.append(f"Done in {(utc_now() - started).total_seconds():.2f}s")
                except Exception as exc:
                    status = IndexStatus.ERROR
                    log.append(f"ERROR: {exc}")
                    logger.error("Linux repo %s (%s) indexing failed: %s", repo_id, repo.slug, exc)

                repo.index_status = status
                repo.index_log = "\n".join(log)[-8000:]
                if status == IndexStatus.READY:
                    repo.last_indexed_at = utc_now()
                await db.commit()
                return status

    async def resume_pending(self) -> None:
        """On startup, re-run indexing for repos left in 'indexing' state (crash / restart)."""
        from app.core.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            ids = (await db.execute(
                select(LinuxRepository.id).where(LinuxRepository.index_status == IndexStatus.INDEXING)
            )).scalars().all()
        for repo_id in ids:
            self.schedule_rebuild(repo_id)


linux_repo_service = LinuxRepoService()
