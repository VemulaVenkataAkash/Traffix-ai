"""Security utilities: password hashing, JWT tokens, Fernet secret encryption, URL masking."""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


def hash_password(password: str) -> str:
    """Hash a password using scrypt with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${base64.b64encode(salt).decode()}${base64.b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification of a password against a stored scrypt hash."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode())
        expected = base64.b64decode(hash_b64.encode())
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(data: dict[str, Any], expires_minutes: Optional[int] = None) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {**data, "exp": expire, "iat": datetime.now(timezone.utc)}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict[str, Any]]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None


def _get_fernet() -> Fernet:
    """Derive a deterministic Fernet cipher from CREDENTIAL_ENCRYPTION_KEY or SECRET_KEY."""
    settings = get_settings()
    if settings.CREDENTIAL_ENCRYPTION_KEY:
        raw_key = settings.CREDENTIAL_ENCRYPTION_KEY.encode("utf-8")
        return Fernet(raw_key)
    digest = hashlib.sha256(f"traffix-ai-fernet:{settings.SECRET_KEY}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt camera RTSP URLs or credentials at rest."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt camera RTSP URLs or credentials strictly inside backend workers."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def mask_stream_url(url: str) -> str:
    """Return a safe display version of an RTSP/HTTP URL with credentials stripped."""
    if not url:
        return ""
    if url.startswith("demo://"):
        return url
    try:
        parsed = urlparse(url)
        if parsed.username or parsed.password:
            host = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            netloc = f"***:***@{host}{port}"
            return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, "", ""))
        # Strip sensitive query params if present
        if parsed.query:
            return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, "", ""))
        return url
    except Exception:
        return re.sub(r"://[^/@]+@", "://***:***@", url)


def redact_secrets_in_text(text: str) -> str:
    """Redact embedded credentials in log messages or exception strings."""
    return re.sub(r"(rtsp|rtsps|http|https)://[^/\s@]+@", r"\1://***:***@", text, flags=re.IGNORECASE)
