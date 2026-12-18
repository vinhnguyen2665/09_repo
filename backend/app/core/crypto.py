"""
Symmetric encryption for secrets stored at rest (e.g. GPG private keys).

Uses Fernet (AES-128-CBC + HMAC-SHA256). The key is derived from
GPG_ENCRYPTION_KEY (or SECRET_KEY when unset), so rotating that value
makes previously stored private keys unreadable: back it up together
with the database.
"""
import base64
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    secret = settings.GPG_ENCRYPTION_KEY or settings.SECRET_KEY
    digest = hashlib.sha256(f"zero9repo-gpg::{secret}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(token: Optional[str]) -> Optional[str]:
    if token is None:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Unable to decrypt stored secret: GPG_ENCRYPTION_KEY/SECRET_KEY changed since it was stored"
        ) from exc
