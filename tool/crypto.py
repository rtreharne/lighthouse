"""Encryption at rest for Canvas API secrets and tokens."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


class DecryptionError(Exception):
    pass


def _fernet():
    key = settings.ENCRYPTION_KEY
    if not key:
        digest = hashlib.sha256(b"lighthouse-encryption:" + settings.SECRET_KEY.encode()).digest()
        key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt(text):
    return _fernet().encrypt(text.encode()).decode() if text else ""


def decrypt(token):
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise DecryptionError("Stored secret can't be decrypted (was SECRET_KEY or ENCRYPTION_KEY changed?).")
