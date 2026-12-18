"""
Client-facing endpoints for Linux repositories, consumed directly by apt and dnf:

    GET|HEAD /repo/apt/<slug>/dists/<codename>/InRelease
    GET|HEAD /repo/apt/<slug>/pool/...
    GET|HEAD /repo/yum/<slug>/repodata/repomd.xml
    GET|HEAD /repo/<type>/<slug>/gpg.key          (always public)

Private repositories require HTTP Basic Auth (username + password or API token),
which apt (auth.conf.d) and dnf (username=/password= in .repo) send natively.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.rbac import authenticate_user_from_request
from app.models.linux_repo import LinuxRepository, LinuxRepoType, RepoVisibility
from app.services.linux import validators as v
from app.services.linux.manager import linux_repo_service

router = APIRouter(tags=["Linux Repositories Gateway"])

CONTENT_TYPES = {
    ".deb": "application/vnd.debian.binary-package",
    ".rpm": "application/x-rpm",
    ".gz": "application/gzip",
    ".xz": "application/x-xz",
    ".zst": "application/zstd",
    ".xml": "application/xml",
    ".asc": "application/pgp-signature",
    ".gpg": "application/pgp-signature",
}


async def _resolve_repo(repo_type: str, slug: str, request: Request, db: AsyncSession) -> LinuxRepository:
    try:
        rtype = LinuxRepoType(repo_type)
        v.validate_slug(slug)
    except (ValueError, v.ValidationError):
        raise HTTPException(status_code=404, detail="Repository not found")
    repo = (await db.execute(
        select(LinuxRepository).where(LinuxRepository.slug == slug, LinuxRepository.repo_type == rtype)
    )).scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    if not repo.enabled:
        raise HTTPException(status_code=503, detail=f"Repository '{slug}' is disabled")
    return repo


async def _require_access(repo: LinuxRepository, request: Request, db: AsyncSession) -> None:
    if repo.visibility != RepoVisibility.PRIVATE:
        return
    user = await authenticate_user_from_request(request, db)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": f'Basic realm="Zero9Repo {repo.slug}"'},
        )


def _media_type(name: str) -> str:
    if name in ("Release", "InRelease", "Packages") or name.endswith(".key"):
        return "text/plain; charset=utf-8"
    for ext, ctype in CONTENT_TYPES.items():
        if name.endswith(ext):
            return ctype
    return "application/octet-stream"


def _listing(repo: LinuxRepository, rel: str, path) -> HTMLResponse:
    """Minimal directory index (handy for humans and `wget -r`)."""
    import html as _html

    entries = sorted(p for p in path.iterdir() if not p.name.startswith("."))
    base = f"/repo/{repo.repo_type.value}/{repo.slug}/{rel}".rstrip("/") + "/"
    rows = []
    if rel:
        rows.append('<li><a href="../">../</a></li>')
    for p in entries:
        name = p.name + ("/" if p.is_dir() else "")
        rows.append(f'<li><a href="{_html.escape(base + name)}">{_html.escape(name)}</a></li>')
    title = _html.escape(base)
    return HTMLResponse(f"<!DOCTYPE html><html><head><title>Index of {title}</title></head>"
                        f"<body><h1>Index of {title}</h1><ul>{''.join(rows)}</ul></body></html>")


async def _serve(repo_type: str, slug: str, path: str, request: Request, db: AsyncSession):
    repo = await _resolve_repo(repo_type, slug, request, db)
    clean = path.strip("/")

    if clean in ("gpg.key", "RPM-GPG-KEY", f"RPM-GPG-KEY-{slug}", "key.asc"):
        if not repo.gpg_key:
            raise HTTPException(status_code=404, detail="This repository has no signing key")
        return PlainTextResponse(repo.gpg_key.public_key, media_type="application/pgp-keys",
                                 headers={"Content-Disposition": f'inline; filename="{slug}.asc"'})

    await _require_access(repo, request, db)

    root = linux_repo_service.repo_root(repo)
    try:
        target = v.safe_join(root, clean)
    except v.ValidationError:
        raise HTTPException(status_code=400, detail="Invalid path")

    if target.is_dir():
        return _listing(repo, clean, target)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")

    headers = {"Cache-Control": "no-cache" if "/dists/" in f"/{clean}" or "repodata/" in clean else "public, max-age=86400"}
    if settings.LINUX_REPO_ACCEL_REDIRECT_PREFIX:
        rel = target.relative_to(linux_repo_service.base_dir).as_posix()
        headers["X-Accel-Redirect"] = f"{settings.LINUX_REPO_ACCEL_REDIRECT_PREFIX.rstrip('/')}/{rel}"
        return Response(status_code=200, headers=headers, media_type=_media_type(target.name))
    return FileResponse(target, media_type=_media_type(target.name), headers=headers)


@router.api_route("/repo/{repo_type}/{slug}/{path:path}", methods=["GET", "HEAD"])
async def linux_repo_file(repo_type: str, slug: str, path: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await _serve(repo_type, slug, path, request, db)


@router.api_route("/repo/{repo_type}/{slug}", methods=["GET", "HEAD"])
async def linux_repo_root(repo_type: str, slug: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await _serve(repo_type, slug, "", request, db)
