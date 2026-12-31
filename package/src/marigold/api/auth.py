from dataclasses import dataclass


@dataclass
class User:
    id: str
    key: str = ""


def _local_authorizer():
    """Accept any request. FastAPI dependency for local use.

    Returns a User with the ID from X-User-Id, or 'local-user'. Keys are not
    validated.
    """
    from fastapi import Header

    async def _auth(
        x_api_key: str = Header(default=""),
        x_user_id: str = Header(default="local-user"),
    ):
        return User(id=x_user_id, key=x_api_key)

    return _auth


def get_authorizer():
    """Return the authorizer for the current environment."""
    return _local_authorizer()


apikey_auth = get_authorizer()
