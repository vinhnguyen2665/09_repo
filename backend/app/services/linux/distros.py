"""
Known Debian / Ubuntu releases (codenames) for the APT repository form.

Sources, best first:
  1. A cached copy of the upstream distro-info-data CSVs, refreshed from
     DISTRO_INFO_REMOTE_URL at most every DISTRO_INFO_REFRESH_HOURS
     (disable by setting DISTRO_INFO_REMOTE_URL to an empty string).
  2. The system package `distro-info-data` (/usr/share/distro-info/*.csv),
     which `apt upgrade` keeps current; it is installed in the Docker image.
  3. A built-in list shipped with Zero9Repo.

Whichever source has the most entries wins, so new releases appear as soon
as any of them knows about them. Any codename can still be typed by hand.
"""
import asyncio
import csv
import datetime
import io
import logging
import time
from pathlib import Path
from typing import Dict, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("zero9repo.linux.distros")

SYSTEM_DIR = Path("/usr/share/distro-info")
DISTROS = ("ubuntu", "debian")

# version, codename (series), name, release date, eol date
BUILTIN: Dict[str, List[tuple]] = {
    "ubuntu": [
        ("20.04 LTS", "focal", "Focal Fossa", "2020-04-23", "2025-05-29"),
        ("22.04 LTS", "jammy", "Jammy Jellyfish", "2022-04-21", "2027-06-01"),
        ("24.04 LTS", "noble", "Noble Numbat", "2024-04-25", "2029-05-31"),
        ("25.04", "plucky", "Plucky Puffin", "2025-04-17", "2026-01-15"),
        ("25.10", "questing", "Questing Quokka", "2025-10-09", "2026-07-09"),
        ("26.04 LTS", "resolute", "Resolute Raccoon", "2026-04-23", "2031-05-29"),
        ("26.10", "stonking", "Stonking Stingray", "2026-10-15", "2027-07-15"),
    ],
    "debian": [
        ("11", "bullseye", "Bullseye", "2021-08-14", "2024-08-14"),
        ("12", "bookworm", "Bookworm", "2023-06-10", "2026-07-11"),
        ("13", "trixie", "Trixie", "2025-08-09", "2028-08-09"),
        ("14", "forky", "Forky", "", ""),
        ("", "sid", "Sid", "", ""),
    ],
}

_cache: Dict[str, object] = {"at": 0.0, "data": None}
_lock: Optional[asyncio.Lock] = None


def _cache_dir() -> Path:
    d = settings.BASE_DATA_DIR / "distro-info"
    d.mkdir(parents=True, exist_ok=True)
    return d


def parse_csv(distro: str, text: str) -> List[dict]:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        series = (row.get("series") or "").strip()
        if not series:
            continue
        out.append({
            "distro": distro,
            "version": (row.get("version") or "").strip(),
            "codename": series,
            "name": (row.get("codename") or "").strip(),
            "release": (row.get("release") or "").strip() or None,
            "eol": (row.get("eol") or "").strip() or None,
        })
    return out


def _builtin(distro: str) -> List[dict]:
    return [
        {"distro": distro, "version": v, "codename": c, "name": n, "release": r or None, "eol": e or None}
        for v, c, n, r, e in BUILTIN[distro]
    ]


def _read(path: Path, distro: str) -> List[dict]:
    try:
        return parse_csv(distro, path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _decorate(entries: List[dict], today: datetime.date) -> List[dict]:
    for e in entries:
        released = e["release"] and e["release"] <= today.isoformat()
        eol = e["eol"] and e["eol"] < today.isoformat()
        e["status"] = "eol" if eol else ("supported" if released else "upcoming")
        e["lts"] = "LTS" in (e["version"] or "")
        e["label"] = f"{e['codename']} ({e['distro'].capitalize()} {e['version']})".replace(" )", ")") if e["version"] else e["codename"]
    return entries


async def _refresh_remote() -> None:
    base = (settings.DISTRO_INFO_REMOTE_URL or "").rstrip("/")
    if not base:
        return
    async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
        for distro in DISTROS:
            try:
                resp = await client.get(f"{base}/{distro}.csv")
                if resp.status_code == 200 and parse_csv(distro, resp.text):
                    (_cache_dir() / f"{distro}.csv").write_text(resp.text, encoding="utf-8")
            except httpx.HTTPError as exc:
                logger.info("distro-info refresh for %s failed: %s", distro, exc)


async def list_distributions(force_refresh: bool = False) -> Dict[str, List[dict]]:
    global _lock
    if _lock is None:
        _lock = asyncio.Lock()
    ttl = max(1, settings.DISTRO_INFO_REFRESH_HOURS) * 3600
    async with _lock:
        if not force_refresh and _cache["data"] and time.time() - float(_cache["at"]) < ttl:
            return _cache["data"]  # type: ignore[return-value]

        cached_file = _cache_dir() / "ubuntu.csv"
        stale = not cached_file.exists() or time.time() - cached_file.stat().st_mtime > ttl
        if force_refresh or stale:
            await _refresh_remote()

        today = datetime.date.today()
        result: Dict[str, List[dict]] = {}
        for distro in DISTROS:
            candidates = [
                _read(_cache_dir() / f"{distro}.csv", distro),
                _read(SYSTEM_DIR / f"{distro}.csv", distro),
                _builtin(distro),
            ]
            best = max(candidates, key=len)
            # keep built-in entries the chosen source may not know yet
            known = {e["codename"] for e in best}
            best = best + [e for e in _builtin(distro) if e["codename"] not in known]
            result[distro] = _decorate(best, today)
        _cache.update(at=time.time(), data=result)
        return result


def suggested_codenames(data: Dict[str, List[dict]], include_eol: bool = False) -> List[dict]:
    """Supported + upcoming releases, newest first (what the UI dropdown shows)."""
    out = []
    for distro in DISTROS:
        entries = [e for e in data.get(distro, []) if include_eol or e["status"] != "eol"]
        entries.sort(key=lambda e: (e["release"] or "9999"), reverse=True)
        out.extend(entries)
    return out
