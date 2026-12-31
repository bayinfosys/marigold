"""Application databases: names, credentials and addresses.

An application with `database = true` has a database and role of its own
name on the `databases` server (docker-compose.databases.yaml).
MARIGOLD_APP_DATABASE in the shell selects an external database instead.

    MARIGOLD_APPLICATION_DATABASE_URL   application database, set in the
                                        application's container
    MARIGOLD_DATABASE_URL               platform database, not available
                                        to applications

Passwords are derived by HMAC from one key, stored in the cache beside
the server's data. The database-setup container creates the role and
database.
"""

import hashlib
import hmac
import os
import secrets

from pathlib import Path

from marigold.cli.host_config import APP_DATABASE_ENV

SCHEMES = ("postgresql://", "postgres://")

KEY_NAME = "data/databases.key"
HOST = "databases"

# Server administrator. The underscore prevents collision with application
# names.
ADMINISTRATOR = "marigold_admin"


def external_url() -> str | None:
    """Return the external database URL of the application being started, or None."""
    value = os.environ.get(APP_DATABASE_ENV, "").strip()

    # Omit the value: it may contain a password.
    if value and not value.startswith(SCHEMES):
        raise ValueError(f"{APP_DATABASE_ENV} must be a connection string, starting postgresql://")

    return value or None


def _key(cache_dir: Path) -> bytes:
    """Return the password key. Created on first use, readable by its owner only."""
    path = cache_dir / KEY_NAME

    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_bytes().strip()

    key = secrets.token_hex(32).encode()

    with os.fdopen(descriptor, "wb") as f:
        f.write(key + b"\n")

    return key


def password(cache_dir: Path, role: str) -> str:
    return hmac.new(_key(cache_dir), role.encode(), hashlib.sha256).hexdigest()


def server_env(cache_dir: Path) -> dict[str, str]:
    """Return the environment of the databases server and database-setup."""
    return {"MARIGOLD_DATABASES_PASSWORD": password(cache_dir, ADMINISTRATOR)}


def application_env(cache_dir: Path, name: str) -> dict[str, str]:
    """Return the database environment of an application's container."""
    secret = password(cache_dir, name)

    return {
        **server_env(cache_dir),
        "MARIGOLD_APPLICATION_DATABASE_NAME": name,
        "MARIGOLD_APPLICATION_DATABASE_PASSWORD": secret,
        "MARIGOLD_APPLICATION_DATABASE_URL": f"postgresql://{name}:{secret}@{HOST}:5432/{name}",
    }
