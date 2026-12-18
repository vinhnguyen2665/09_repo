"""
Management API for Linux package repositories (APT / YUM-DNF) and GPG keys.

    /api/linux/gpg-keys                 GET, POST (generate)
    /api/linux/gpg-keys/import          POST
    /api/linux/gpg-keys/{id}            DELETE
    /api/linux/gpg-keys/{id}/public     GET (armored public key)
    /api/linux/repos                    GET, POST
    /api/linux/repos/{id|slug}          GET, PUT, DELETE
    /api/linux/repos/{id|slug}/rebuild  POST
    /api/linux/repos/{id|slug}/snippets GET
    /api/linux/repos/{id|slug}/packages GET, POST (multipart upload)
    /api/linux/repos/{id|slug}/packages/{package_id}  DELETE
"""
import uuid
from pathlib import Path
from typing import List, Optional

import aiofiles
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.repo_dispatcher import get_effective_base_url
from app.core.config import settings
from app.core.crypto import encrypt_secret
from app.core.database import get_db
from app.core.rbac import require_admin, require_developer, require_reader
from app.models.linux_repo import (
    GpgKey, IndexStatus, LinuxPackage, LinuxRepoType, LinuxRepository,
)
from app.models.user import User
from app.schemas.linux_repo import (
    ClientSnippet, GpgKeyGenerate, GpgKeyImport, GpgKeyOut, LinuxPackageOut,
    LinuxRepoCreate, LinuxRepoOut, LinuxRepoUpdate, PackageUploadResult,
)
from app.services.linux import gpg as gpg_service
from app.services.linux import validators as v
from app.services.linux.distros import list_distributions, list_el_versions, suggested_codenames
from app.services.linux.manager import PACKAGE_EXT, linux_repo_service
from app.services.linux.snippets import build_snippets, repo_url

router = APIRouter(prefix="/linux", tags=["Linux Package Repositories"])


# ------------------------------------------------------------------ helpers --

async def _get_repo(db: AsyncSession, ref: str) -> LinuxRepository:
    if ref.isdigit():
        stmt = select(LinuxRepository).where(LinuxRepository.id == int(ref))
    else:
        stmt = select(LinuxRepository).where(LinuxRepository.slug == ref)
    repo = (await db.execute(stmt)).scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=404, detail="Linux repository not found")
    return repo


async def _get_key(db: AsyncSession, key_id: int) -> GpgKey:
    key = await db.get(GpgKey, key_id)
    if not key:
        raise HTTPException(status_code=404, detail="GPG key not found")
    return key


def _repo_out(repo: LinuxRepository, request: Request, count: int = 0, size: int = 0) -> LinuxRepoOut:
    out = LinuxRepoOut.model_validate(repo)
    out.components = list(repo.components or [])
    out.architectures = list(repo.architectures or [])
    if repo.gpg_key:
        out.gpg_key_name = repo.gpg_key.name
        out.gpg_fingerprint = repo.gpg_key.fingerprint
    out.repo_url = repo_url(get_effective_base_url(request), repo)
    out.package_count = count or 0
    out.total_size_bytes = size or 0
    return out


def _pkg_out(pkg: LinuxPackage, repo: LinuxRepository, request: Request) -> LinuxPackageOut:
    out = LinuxPackageOut.model_validate(pkg)
    out.download_url = f"{repo_url(get_effective_base_url(request), repo)}/{pkg.rel_path}"
    return out


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


# ------------------------------------------------------------ distributions --

@router.get("/distributions")
async def get_distributions(
    refresh: bool = Query(False, description="Force a refresh from upstream distro-info-data"),
    include_eol: bool = Query(True, description="Include end-of-life releases (flagged status=eol)"),
    _: User = Depends(require_reader),
):
    """Known Debian / Ubuntu codenames (auto-updated from distro-info-data)."""
    data = await list_distributions(force_refresh=refresh)
    el_versions = await list_el_versions(force_refresh=refresh)
    if not include_eol:
        el_versions = [e for e in el_versions if e["status"] != "eol"]
    return {
        "codenames": suggested_codenames(data, include_eol=include_eol),
        "el_versions": el_versions,
        "all": data,
    }


# ----------------------------------------------------------------- GPG keys --

@router.get("/gpg-keys", response_model=List[GpgKeyOut])
async def list_gpg_keys(_: User = Depends(require_reader), db: AsyncSession = Depends(get_db)):
    keys = (await db.execute(select(GpgKey).order_by(GpgKey.name))).scalars().all()
    repos = (await db.execute(select(LinuxRepository.slug, LinuxRepository.gpg_key_id))).all()
    out = []
    for k in keys:
        item = GpgKeyOut.model_validate(k)
        item.used_by = [slug for slug, kid in repos if kid == k.id]
        out.append(item)
    return out


async def _store_key(db: AsyncSession, name: str, material: gpg_service.GpgKeyMaterial, passphrase: Optional[str]) -> GpgKey:
    import datetime

    if (await db.execute(select(GpgKey).where(GpgKey.name == name))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"A GPG key named '{name}' already exists")
    if (await db.execute(select(GpgKey).where(GpgKey.fingerprint == material.fingerprint))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Key {material.fingerprint} is already stored")
    key = GpgKey(
        name=name,
        fingerprint=material.fingerprint,
        uid=material.uid,
        algorithm=material.algorithm,
        public_key=material.public_key,
        private_key_encrypted=encrypt_secret(material.private_key),
        passphrase_encrypted=encrypt_secret(passphrase) if passphrase else None,
        expires_at=datetime.datetime.fromtimestamp(material.expires_at, datetime.timezone.utc) if material.expires_at else None,
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)
    gpg_service.export_public_key_file(key.fingerprint, key.public_key)
    return key


@router.post("/gpg-keys", response_model=GpgKeyOut, status_code=status.HTTP_201_CREATED)
async def generate_gpg_key(req: GpgKeyGenerate, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    try:
        material = await gpg_service.generate_key(req.owner_name, req.owner_email, req.algorithm, req.expire)
    except gpg_service.GpgError as exc:
        raise _bad(exc)
    return GpgKeyOut.model_validate(await _store_key(db, req.name, material, None))


@router.post("/gpg-keys/import", response_model=GpgKeyOut, status_code=status.HTTP_201_CREATED)
async def import_gpg_key(req: GpgKeyImport, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    try:
        material = await gpg_service.import_key(req.private_key, req.passphrase)
    except gpg_service.GpgError as exc:
        raise _bad(exc)
    return GpgKeyOut.model_validate(await _store_key(db, req.name, material, req.passphrase))


@router.get("/gpg-keys/{key_id}/public", response_class=PlainTextResponse)
async def get_public_key(key_id: int, _: User = Depends(require_reader), db: AsyncSession = Depends(get_db)):
    key = await _get_key(db, key_id)
    return PlainTextResponse(key.public_key, media_type="application/pgp-keys")


@router.delete("/gpg-keys/{key_id}")
async def delete_gpg_key(key_id: int, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    key = await _get_key(db, key_id)
    used = (await db.execute(select(LinuxRepository.slug).where(LinuxRepository.gpg_key_id == key_id))).scalars().all()
    if used:
        raise HTTPException(status_code=400, detail=f"Key is still attached to: {', '.join(used)}")
    await db.delete(key)
    await db.commit()
    return {"status": "success", "message": f"GPG key '{key.name}' deleted"}


# ------------------------------------------------------------- repositories --

@router.get("/repos", response_model=List[LinuxRepoOut])
async def list_linux_repos(request: Request, _: User = Depends(require_reader), db: AsyncSession = Depends(get_db)):
    repos = (await db.execute(select(LinuxRepository).order_by(LinuxRepository.repo_type, LinuxRepository.slug))).scalars().unique().all()
    stats = dict()
    for repo_id, count, size in (await db.execute(
        select(LinuxPackage.repo_id, func.count(LinuxPackage.id), func.sum(LinuxPackage.size_bytes)).group_by(LinuxPackage.repo_id)
    )).all():
        stats[repo_id] = (count, size)
    return [_repo_out(r, request, *stats.get(r.id, (0, 0))) for r in repos]


@router.post("/repos", response_model=LinuxRepoOut, status_code=status.HTTP_201_CREATED)
async def create_linux_repo(req: LinuxRepoCreate, request: Request, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(LinuxRepository).where(LinuxRepository.slug == req.slug))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"A Linux repository with slug '{req.slug}' already exists")
    if req.gpg_key_id:
        await _get_key(db, req.gpg_key_id)
    repo = LinuxRepository(
        name=req.name.strip(),
        slug=req.slug,
        description=req.description or "",
        repo_type=req.repo_type,
        visibility=req.visibility,
        enabled=req.enabled,
        distribution=req.distribution,
        components=req.components,
        architectures=req.architectures,
        el_version=req.el_version,
        retention_max_versions=req.retention_max_versions,
        gpg_key_id=req.gpg_key_id or None,
        index_status=IndexStatus.INDEXING,
    )
    db.add(repo)
    await db.commit()
    await db.refresh(repo)
    # Publish empty (but valid, signed) metadata right away
    linux_repo_service.schedule_rebuild(repo.id)
    return _repo_out(repo, request)


@router.get("/repos/{repo_ref}", response_model=LinuxRepoOut)
async def get_linux_repo(repo_ref: str, request: Request, _: User = Depends(require_reader), db: AsyncSession = Depends(get_db)):
    repo = await _get_repo(db, repo_ref)
    count, size = (await db.execute(
        select(func.count(LinuxPackage.id), func.sum(LinuxPackage.size_bytes)).where(LinuxPackage.repo_id == repo.id)
    )).first() or (0, 0)
    return _repo_out(repo, request, count, size)


@router.put("/repos/{repo_ref}", response_model=LinuxRepoOut)
async def update_linux_repo(repo_ref: str, req: LinuxRepoUpdate, request: Request, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    repo = await _get_repo(db, repo_ref)
    reindex = False
    try:
        if req.name is not None:
            repo.name = req.name.strip()
        if req.description is not None:
            repo.description = req.description
            reindex = True
        if req.visibility is not None:
            repo.visibility = req.visibility
        if req.enabled is not None:
            repo.enabled = req.enabled
        if req.gpg_key_id is not None:
            if req.gpg_key_id == 0:
                repo.gpg_key_id = None
            else:
                await _get_key(db, req.gpg_key_id)
                repo.gpg_key_id = req.gpg_key_id
            reindex = True

        used = (await db.execute(
            select(LinuxPackage.component, LinuxPackage.arch).where(LinuxPackage.repo_id == repo.id).distinct()
        )).all()
        used_components = {c for c, _ in used if c}
        used_arches = {a for _, a in used}

        if repo.repo_type == LinuxRepoType.APT:
            if req.distribution is not None:
                repo.distribution = v.validate_codename(req.distribution)
                reindex = True
            if req.components is not None:
                comps = v.validate_list(req.components, v.validate_component, "component")
                missing = used_components - set(comps)
                if missing:
                    raise HTTPException(status_code=400, detail=f"Components still contain packages: {', '.join(sorted(missing))}")
                repo.components = comps
                reindex = True
            if req.architectures is not None:
                arches = v.validate_list(req.architectures, v.validate_apt_arch, "architecture")
                missing = used_arches - set(arches) - {"all"}
                if missing:
                    raise HTTPException(status_code=400, detail=f"Architectures still contain packages: {', '.join(sorted(missing))}")
                repo.architectures = arches
                reindex = True
        else:
            if req.el_version is not None:
                repo.el_version = v.validate_el_version(req.el_version)
            if req.architectures is not None:
                arches = v.validate_list(req.architectures, v.validate_rpm_arch, "architecture")
                missing = used_arches - set(arches) - {"noarch"}
                if missing:
                    raise HTTPException(status_code=400, detail=f"Architectures still contain packages: {', '.join(sorted(missing))}")
                repo.architectures = arches
    except v.ValidationError as exc:
        raise _bad(exc)

    retention_changed = False
    if req.retention_max_versions is not None:
        repo.retention_max_versions = req.retention_max_versions or None
        retention_changed = bool(repo.retention_max_versions)

    if reindex:
        repo.index_status = IndexStatus.INDEXING
    await db.commit()
    await db.refresh(repo)
    if retention_changed:
        await linux_repo_service.enforce_retention_all(db, repo)
    if reindex:
        linux_repo_service.schedule_rebuild(repo.id)
    return await get_linux_repo(str(repo.id), request, _, db)


@router.delete("/repos/{repo_ref}")
async def delete_linux_repo(repo_ref: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    repo = await _get_repo(db, repo_ref)
    await linux_repo_service.delete_repository_files(repo)
    pkgs = (await db.execute(select(LinuxPackage).where(LinuxPackage.repo_id == repo.id))).scalars().all()
    for p in pkgs:
        await db.delete(p)
    await db.delete(repo)
    await db.commit()
    return {"status": "success", "message": f"Linux repository '{repo.slug}' deleted"}


@router.post("/repos/{repo_ref}/rebuild", response_model=LinuxRepoOut)
async def rebuild_linux_repo(
    repo_ref: str, request: Request,
    wait: bool = Query(False, description="Block until indexing finishes"),
    _: User = Depends(require_developer), db: AsyncSession = Depends(get_db),
):
    repo = await _get_repo(db, repo_ref)
    repo.index_status = IndexStatus.INDEXING
    await db.commit()
    linux_repo_service.schedule_rebuild(repo.id)
    if wait:
        await linux_repo_service.wait_for_index(repo.id)
        await db.refresh(repo)
    return await get_linux_repo(str(repo.id), request, _, db)


@router.get("/repos/{repo_ref}/snippets", response_model=List[ClientSnippet])
async def get_linux_repo_snippets(repo_ref: str, request: Request, _: User = Depends(require_reader), db: AsyncSession = Depends(get_db)):
    repo = await _get_repo(db, repo_ref)
    return build_snippets(get_effective_base_url(request), repo)


# ----------------------------------------------------------------- packages --

@router.get("/repos/{repo_ref}/packages", response_model=List[LinuxPackageOut])
async def list_linux_packages(
    repo_ref: str, request: Request,
    search: Optional[str] = Query(None, max_length=128),
    _: User = Depends(require_reader), db: AsyncSession = Depends(get_db),
):
    repo = await _get_repo(db, repo_ref)
    stmt = select(LinuxPackage).where(LinuxPackage.repo_id == repo.id)
    if search:
        stmt = stmt.where(LinuxPackage.name.ilike(f"%{search}%"))
    stmt = stmt.order_by(LinuxPackage.name, LinuxPackage.created_at.desc())
    return [_pkg_out(p, repo, request) for p in (await db.execute(stmt)).scalars().all()]


@router.post("/repos/{repo_ref}/packages", response_model=PackageUploadResult, status_code=status.HTTP_201_CREATED)
async def upload_linux_package(
    repo_ref: str,
    request: Request,
    file: UploadFile = File(...),
    component: Optional[str] = Form(None),
    overwrite: bool = Form(False),
    wait: bool = Query(False, description="Block until the metadata is rebuilt"),
    user: User = Depends(require_developer),
    db: AsyncSession = Depends(get_db),
):
    repo = await _get_repo(db, repo_ref)
    if not repo.enabled:
        raise HTTPException(status_code=503, detail=f"Repository '{repo.slug}' is disabled")

    ext = PACKAGE_EXT[repo.repo_type]
    try:
        filename = v.validate_upload_filename(file.filename or "")
    except v.ValidationError as exc:
        raise _bad(exc)
    if not filename.lower().endswith(f".{ext}"):
        raise HTTPException(status_code=400, detail=f"{repo.repo_type.value.upper()} repositories accept .{ext} files only")

    # Stream to a temp file (outside the published tree) with a size limit
    max_bytes = settings.LINUX_MAX_UPLOAD_MB * 1024 * 1024
    tmp_dir = settings.TEMP_DIR / "linux-uploads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"{uuid.uuid4().hex}.{ext}"
    size = 0
    try:
        async with aiofiles.open(tmp_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(status_code=413, detail=f"Package exceeds LINUX_MAX_UPLOAD_MB ({settings.LINUX_MAX_UPLOAD_MB} MB)")
                await out.write(chunk)
        if size == 0:
            raise HTTPException(status_code=400, detail="Empty upload")

        pkg, removed = await linux_repo_service.add_package(
            db, repo, tmp_path, component=component, overwrite=overwrite, username=user.username,
        )
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    if wait:
        await linux_repo_service.wait_for_index(repo.id)
        await db.refresh(repo)

    return PackageUploadResult(
        package=_pkg_out(pkg, repo, request),
        removed_by_retention=[LinuxPackageOut.model_validate(p) for p in removed],
        index_status=repo.index_status,
    )


@router.delete("/repos/{repo_ref}/packages/{package_id}")
async def delete_linux_package(
    repo_ref: str, package_id: int,
    wait: bool = Query(False),
    _: User = Depends(require_developer), db: AsyncSession = Depends(get_db),
):
    repo = await _get_repo(db, repo_ref)
    pkg = await db.get(LinuxPackage, package_id)
    if not pkg or pkg.repo_id != repo.id:
        raise HTTPException(status_code=404, detail="Package not found in this repository")
    label = f"{pkg.name} {pkg.full_version} ({pkg.arch})"
    await linux_repo_service.delete_package(db, repo, pkg)
    if wait:
        await linux_repo_service.wait_for_index(repo.id)
    return {"status": "success", "message": f"Deleted {label}; metadata rebuild queued"}
