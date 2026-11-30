"""Secrets kept in the database (an AI provider's key and headers, the
backup passphrase) and notes people write are stored encrypted with a key
derived from data_dir/secret.key, so a copy of the database alone, such as an
external Postgres or a dump, doesn't reveal them. Values saved before this
existed are read as they are and encrypted on the next save.

The key sits on the same disk as the data, and goes in the encrypted backups. So
this doesn't protect against someone who has the whole server: encrypt its disk
for that. Lab values and report text aren't encrypted, because TabberHealth searches
and charts them."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from .config import get_settings

PREFIX = "sealed:"


def _box() -> Fernet:
    # This keeps the app's old name on purpose: changing it would make everything already sealed unreadable.
    # The label is part of the stored format, from before the app was renamed: changed, nothing sealed with it could
    # be opened again. Nobody sees it.
    key = hashlib.sha256(b"kinchart settings v1:" + get_settings().secret_key().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(value: str | None) -> str:
    if not value or value.startswith(PREFIX):
        return value or ""
    return PREFIX + _box().encrypt(value.encode()).decode()


def unseal(value: str | None) -> str:
    if not value or not value.startswith(PREFIX):
        return value or ""
    try:
        return _box().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        return ""  # secret.key changed: the secret has to be entered again


UNREADABLE = "(This note can't be read: the key it was encrypted with is missing. Restore secret.key from a backup.)"


class SealedText(TypeDecorator):
    """Text the database only ever holds encrypted. Can't be filtered or searched in SQL."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else seal(value)

    def process_result_value(self, value, dialect):
        if not value or not value.startswith(PREFIX):
            return value
        return unseal(value) or UNREADABLE
