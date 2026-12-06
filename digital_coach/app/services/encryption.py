import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


def _fernet() -> Fernet | None:
    if not settings.message_encryption_key:
        return None
    key = settings.message_encryption_key.encode()
    if len(key) != 44:
        key = base64.urlsafe_b64encode(hashlib.sha256(key).digest())
    return Fernet(key)


def encrypt_text(plain: str | None) -> str | None:
    if plain is None:
        return None
    f = _fernet()
    if not f:
        return plain
    return f.encrypt(plain.encode()).decode()


def decrypt_text(stored: str | None) -> str | None:
    if stored is None:
        return None
    f = _fernet()
    if not f:
        return stored
    try:
        return f.decrypt(stored.encode()).decode()
    except InvalidToken:
        return stored