from __future__ import annotations

import hashlib
import os
import secrets

import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def generate_api_key() -> str:
    return f"fxai_{secrets.token_urlsafe(32)}"


def generate_secure_token(length: int = 64) -> str:
    return secrets.token_urlsafe(length)


def generate_otp_secret() -> tuple[str, str]:
    secret = secrets.token_hex(16)
    uri = f"otpauth://totp/ForexAISystem?secret={secret}&issuer=ForexAISystem"
    return secret, uri


def hash_api_key(api_key: str) -> str:
    salt = os.urandom(32)
    key_hash = hashlib.pbkdf2_hmac("sha256", api_key.encode(), salt, 100000)
    return salt.hex() + ":" + key_hash.hex()


def verify_api_key(api_key: str, stored_hash: str) -> bool:
    try:
        salt_hex, key_hash_hex = stored_hash.split(":")
        salt = bytes.fromhex(salt_hex)
        stored_key_hash = bytes.fromhex(key_hash_hex)
        computed_hash = hashlib.pbkdf2_hmac("sha256", api_key.encode(), salt, 100000)
        return computed_hash == stored_key_hash
    except (ValueError, TypeError):
        return False
