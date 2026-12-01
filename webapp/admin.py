"""Administrator credentials shared by the Python and PHP deployments."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets


_ROUNDS = 600_000
_HASH_PREFIX = f"pbkdf2_sha256${_ROUNDS}$"
_HASH = re.compile(re.escape(_HASH_PREFIX) + r"([0-9a-f]{32})\$([0-9a-f]{64})")
_BASIC = re.compile(r"(?i:basic) +([A-Za-z0-9+/]+={0,2})")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MIN_PASSWORD = 12
_MAX_PASSWORD_BYTES = 1024
_MAX_USERNAME_BYTES = 64


def _valid_username(value: str) -> bool:
    return (bool(value) and ":" not in value and not _CONTROL.search(value)
            and len(value.encode("utf-8")) <= _MAX_USERNAME_BYTES)


def _valid_password(value: str) -> bool:
    return (len(value) >= _MIN_PASSWORD and not _CONTROL.search(value)
            and len(value.encode("utf-8")) <= _MAX_PASSWORD_BYTES)


def _digest(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ROUNDS).hex()


def has_admin_account(settings: dict) -> bool:
    return all(isinstance(settings.get(key), str) and settings[key]
               for key in ("admin_username", "admin_password_hash"))


def admin_config(current: dict, body: dict, token_enabled: bool = False) -> dict:
    """Return updated settings. Only known administrative fields can change here."""
    updated = dict(current)
    current_username = current.get("admin_username") or ""
    username = body.get("admin_username", current_username)
    password = body.get("admin_password", "")
    remove = body.get("remove_admin", False)
    access = body.get("api_access", current.get("api_access", "open"))

    if not isinstance(username, str) or not isinstance(password, str) or type(remove) is not bool:
        raise ValueError("Invalid administrator account fields.")
    username = username.strip(" ")
    if username and not _valid_username(username):
        raise ValueError("Administrator username must be at most 64 UTF-8 bytes, without a colon or control characters.")
    if access not in ("open", "admin"):
        raise ValueError("Select Open or Administrator only for data API access.")

    if remove:
        if password or username not in ("", current_username):
            raise ValueError("Save the new administrator account separately from removing the current account.")
        updated.update(admin_username="", admin_password_hash="")
    elif password:
        if not username:
            raise ValueError("Enter an administrator username.")
        if not _valid_password(password):
            raise ValueError("Administrator password must have at least 12 characters and at most 1024 UTF-8 bytes, without control characters.")
        salt = secrets.token_bytes(16)
        updated.update(admin_username=username, admin_password_hash=_HASH_PREFIX + salt.hex() + "$" + _digest(password, salt))
    elif username:
        if not has_admin_account(current):
            raise ValueError("Enter a password to set up the administrator account.")
        updated["admin_username"] = username

    if access == "admin" and not (has_admin_account(updated) or token_enabled):
        raise ValueError("Set up an administrator account before restricting data API access.")
    updated["api_access"] = access
    return updated


def account_matches(settings: dict, username: str | None, password: str | None) -> bool:
    if not has_admin_account(settings) or not isinstance(username, str) or not isinstance(password, str):
        return False
    try:
        if not _valid_username(username) or not _valid_password(password):
            return False
        stored = _HASH.fullmatch(settings["admin_password_hash"])
        if not stored:
            return False
        salt, expected = stored.groups()
        password_matches = hmac.compare_digest(expected, _digest(password, bytes.fromhex(salt)))
        username_matches = hmac.compare_digest(settings["admin_username"].encode("utf-8"), username.encode("utf-8"))
        return username_matches and password_matches
    except (TypeError, ValueError):
        return False


def basic_credentials(header: str | None) -> tuple[str, str] | None:
    if not isinstance(header, str) or len(header) > 2048:
        return None
    token = _BASIC.fullmatch(header)
    if not token:
        return None
    try:
        encoded = token.group(1)
        decoded = base64.b64decode(encoded, validate=True)
        if base64.b64encode(decoded).decode("ascii") != encoded:
            return None
        username, separator, password = decoded.decode("utf-8").partition(":")
        if separator and _valid_username(username) and _valid_password(password):
            return username, password
    except (binascii.Error, UnicodeError):
        pass
    return None
