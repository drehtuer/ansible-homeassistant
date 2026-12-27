"""Password hashes for Mosquitto's password file."""

from __future__ import annotations

import base64
import hashlib

# What mosquitto_passwd uses by default.
ITERATIONS = 20000


def hash_password(password: str, salt: bytes) -> str:
    """Hash a password as ``mosquitto_passwd -H sha512-pbkdf2`` does."""
    key = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, ITERATIONS)
    return f"$7${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}"


def mosquitto_password(password: str, salt_seed: str) -> str:
    """Hash a password with a salt that stays the same between runs.

    mosquitto_passwd takes a new random salt every time, so the file would
    never be unchanged. Here the salt comes from ``salt_seed``, which has to be
    unique for each user and host. A salt is not a secret; the password must
    not be part of the seed.
    """
    return hash_password(str(password), hashlib.sha512(str(salt_seed).encode()).digest())


class FilterModule:
    def filters(self) -> dict[str, object]:
        return {"mosquitto_password": mosquitto_password}
