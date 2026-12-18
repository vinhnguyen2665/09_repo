"""
GnuPG operations: key generation, key import and metadata signing.

Every operation runs in a throw-away GNUPGHOME (created under /tmp so the
gpg-agent socket path stays short) into which the needed key is imported,
and which is wiped afterwards. Private keys are kept encrypted in the
database and only exist in clear inside that temporary keyring.

gpg is always called with an argument list (never through a shell).
"""
import asyncio
import os
import re
import shutil
import tempfile
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, List, Optional, Tuple

from app.core.config import settings

UID_NAME_RE = re.compile(r"^[A-Za-z0-9 ._()'+-]{1,128}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


class GpgError(RuntimeError):
    pass


@dataclass
class GpgKeyMaterial:
    fingerprint: str
    uid: str
    algorithm: str
    public_key: str
    private_key: str
    expires_at: Optional[int] = None   # epoch seconds


async def _run(args: List[str], home: Path, stdin: Optional[bytes] = None, timeout: int = 120) -> Tuple[int, bytes, bytes]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GNUPGHOME": str(home),
        "LANG": "C",
        "LC_ALL": "C",
    }
    proc = await asyncio.create_subprocess_exec(
        settings.GPG_BINARY, "--homedir", str(home), "--batch", "--no-tty", *args,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise GpgError(f"gpg timed out: {' '.join(args[:2])}")
    return proc.returncode, out, err


async def _run_ok(args: List[str], home: Path, stdin: Optional[bytes] = None, timeout: int = 120) -> bytes:
    code, out, err = await _run(args, home, stdin, timeout)
    if code != 0:
        raise GpgError(err.decode("utf-8", "replace").strip()[-1500:] or f"gpg exited with {code}")
    return out


@asynccontextmanager
async def temp_gnupg_home() -> AsyncIterator[Path]:
    home = Path(tempfile.mkdtemp(prefix="z9r-gnupg-"))
    os.chmod(home, 0o700)
    (home / "gpg-agent.conf").write_text("allow-loopback-pinentry\n")
    (home / "gpg.conf").write_text("personal-digest-preferences SHA512 SHA384 SHA256\ncert-digest-algo SHA512\n")
    try:
        yield home
    finally:
        try:
            proc = await asyncio.create_subprocess_exec(
                "gpgconf", "--homedir", str(home), "--kill", "all",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=10)
        except Exception:
            pass
        shutil.rmtree(home, ignore_errors=True)


def _parse_secret_listing(listing: str) -> Tuple[str, str, str, Optional[int]]:
    """Parse `--list-secret-keys --with-colons` -> (fingerprint, uid, algo, expires)."""
    fpr = uid = algo = ""
    expires: Optional[int] = None
    seen_sec = False
    for line in listing.splitlines():
        parts = line.split(":")
        if parts[0] == "sec" and not seen_sec:
            seen_sec = True
            algo_id = parts[3]
            length = parts[2]
            algo = {"1": f"rsa{length}", "17": f"dsa{length}", "19": "ecdsa", "22": "ed25519"}.get(algo_id, f"algo{algo_id}")
            if len(parts) > 16 and parts[16] == "ed25519":
                algo = "ed25519"
            if parts[6].isdigit():
                expires = int(parts[6])
        elif parts[0] == "fpr" and seen_sec and not fpr:
            fpr = parts[9]
        elif parts[0] == "uid" and seen_sec and not uid:
            uid = parts[9]
    if not fpr:
        raise GpgError("No secret key found in the provided key material")
    return fpr, uid, algo, expires


async def _passphrase_args(passphrase: Optional[str]) -> List[str]:
    if passphrase:
        return ["--pinentry-mode", "loopback", "--passphrase-fd", "0"]
    return ["--pinentry-mode", "loopback", "--passphrase", ""]


async def generate_key(name: str, email: str, algorithm: str = "ed25519", expire: str = "0") -> GpgKeyMaterial:
    if not UID_NAME_RE.fullmatch(name or ""):
        raise GpgError("Invalid key owner name")
    if not EMAIL_RE.fullmatch(email or ""):
        raise GpgError("Invalid key email")
    if not re.fullmatch(r"0|[1-9][0-9]{0,3}[dwmy]?", expire or "0"):
        raise GpgError("Invalid expiry (use 0, or e.g. 2y / 365d)")

    if algorithm == "ed25519":
        key_params = "Key-Type: eddsa\nKey-Curve: ed25519\nKey-Usage: sign\n"
    elif algorithm in ("rsa4096", "rsa3072"):
        key_params = f"Key-Type: RSA\nKey-Length: {algorithm[3:]}\nKey-Usage: sign\n"
    else:
        raise GpgError(f"Unsupported algorithm '{algorithm}'")

    params = (
        f"{key_params}"
        f"Name-Real: {name}\n"
        f"Name-Email: {email}\n"
        f"Expire-Date: {expire}\n"
        "%no-protection\n"
        "%commit\n"
    )
    async with temp_gnupg_home() as home:
        await _run_ok(["--generate-key"], home, stdin=params.encode("utf-8"), timeout=600)
        listing = (await _run_ok(["--list-secret-keys", "--with-colons", "--fingerprint"], home)).decode()
        fpr, uid, algo, expires = _parse_secret_listing(listing)
        public = (await _run_ok(["--armor", "--export", fpr], home)).decode()
        private = (await _run_ok(["--pinentry-mode", "loopback", "--passphrase", "", "--armor", "--export-secret-keys", fpr], home)).decode()
    return GpgKeyMaterial(fingerprint=fpr, uid=uid, algorithm=algorithm, public_key=public, private_key=private, expires_at=expires)


async def import_key(armored_private_key: str, passphrase: Optional[str] = None) -> GpgKeyMaterial:
    if "BEGIN PGP PRIVATE KEY BLOCK" not in (armored_private_key or ""):
        raise GpgError("Expected an ASCII-armored private key (-----BEGIN PGP PRIVATE KEY BLOCK-----)")
    if len(armored_private_key) > 256 * 1024:
        raise GpgError("Key material too large")
    async with temp_gnupg_home() as home:
        await _run_ok(["--import"], home, stdin=armored_private_key.encode("utf-8"))
        listing = (await _run_ok(["--list-secret-keys", "--with-colons", "--fingerprint"], home)).decode()
        fpr, uid, algo, expires = _parse_secret_listing(listing)
        # Prove the key can actually sign with the given passphrase
        stdin = (passphrase + "\n").encode() if passphrase else None
        args = await _passphrase_args(passphrase)
        await _run_ok(args + ["--local-user", fpr, "--armor", "--detach-sign", "--output", str(home / "probe.asc"), str(home / "gpg.conf")], home, stdin=stdin)
        public = (await _run_ok(["--armor", "--export", fpr], home)).decode()
    return GpgKeyMaterial(fingerprint=fpr, uid=uid, algorithm=algo, public_key=public, private_key=armored_private_key, expires_at=expires)


class Signer:
    """Signs files with one private key inside a temporary keyring."""

    def __init__(self, home: Path, fingerprint: str, passphrase: Optional[str]):
        self.home = home
        self.fingerprint = fingerprint
        self.passphrase = passphrase

    async def _sign(self, mode: List[str], src: Path, dst: Path) -> None:
        stdin = (self.passphrase + "\n").encode() if self.passphrase else None
        args = await _passphrase_args(self.passphrase)
        if dst.exists():
            dst.unlink()
        await _run_ok(
            args + ["--yes", "--local-user", self.fingerprint, "--digest-algo", "SHA512", *mode, "--output", str(dst), str(src)],
            self.home, stdin=stdin,
        )

    async def clearsign(self, src: Path, dst: Path) -> None:
        await self._sign(["--clearsign"], src, dst)

    async def detach_sign(self, src: Path, dst: Path, armor: bool = True) -> None:
        await self._sign((["--armor"] if armor else []) + ["--detach-sign"], src, dst)


@asynccontextmanager
async def signer_for(private_key: str, fingerprint: str, passphrase: Optional[str]) -> AsyncIterator[Signer]:
    async with temp_gnupg_home() as home:
        await _run_ok(["--import"], home, stdin=private_key.encode("utf-8"))
        yield Signer(home, fingerprint, passphrase)


async def verify(public_key: str, signed: Path, signature: Optional[Path] = None) -> bool:
    """Verify a clearsigned file or a detached signature (used in tests / health checks)."""
    async with temp_gnupg_home() as home:
        await _run_ok(["--import"], home, stdin=public_key.encode("utf-8"))
        args = ["--verify", str(signature), str(signed)] if signature else ["--verify", str(signed)]
        code, _, _ = await _run(args, home)
        return code == 0


def export_public_key_file(fingerprint: str, public_key: str) -> Path:
    """Keep a copy of every public key in GPG_KEYS_DIR (handy for backups / static serving)."""
    target = settings.GPG_KEYS_DIR / f"{fingerprint}.asc"
    target.write_text(public_key)
    return target
