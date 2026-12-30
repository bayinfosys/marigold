"""Databases for applications: names, passwords and addresses.

An application with `database = true` has a database and a role of its
own name on the `databases` server (docker-compose.databases.yaml),
unless the shell that starts it sets MARIGOLD_APP_DATABASE to a database
elsewhere. Either way its code sees one variable,
MARIGOLD_APPLICATION_DATABASE_URL. The platform's own database is
MARIGOLD_DATABASE_URL, which no application is given. The CLI works out
the passwords and hands them to the containers; the database-setup
container creates the role and the database.

Passwords come from one key, made on first use and kept in the cache
beside the server's data. Each is the key's HMAC of who it is for, so
there is no list of them to store, and one reveals nothing about
another.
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

# The server's administrator. Application names hold no underscore, so
# none can be this.
ADMINISTRATOR = "marigold_admin"


def external_url() -> str | None:
    """The database elsewhere for the application being started, if any."""
    value = os.environ.get(APP_DATABASE_ENV, "").strip()

    # The value may hold a password, so the message leaves it out.
    if value and not value.startswith(SCHEMES):
        raise ValueError(f"{APP_DATABASE_ENV} must be a connection string, starting postgresql://")

    return value or None


def _key(cache_dir: Path) -> bytes:
    """The key, created on first use and readable by its owner only."""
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
    """What the databases server and database-setup read."""
    return {"MARIGOLD_DATABASES_PASSWORD": password(cache_dir, ADMINISTRATOR)}


def application_env(cache_dir: Path, name: str) -> dict[str, str]:
    """What one application's containers read."""
    secret = password(cache_dir, name)

    return {
        **server_env(cache_dir),
        "MARIGOLD_APPLICATION_DATABASE_NAME": name,
        "MARIGOLD_APPLICATION_DATABASE_PASSWORD": secret,
        "MARIGOLD_APPLICATION_DATABASE_URL": f"postgresql://{name}:{secret}@{HOST}:5432/{name}",
    }
