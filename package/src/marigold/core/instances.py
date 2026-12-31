"""Application instances: endpoint declaration and host names."""

import re

from pydantic import BaseModel, Field, field_validator

OPERATION_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


class Endpoint(BaseModel):
    """HTTP API of an application, declared in [application.endpoint].

    port      container port
    openapi   path of the OpenAPI document
    tools     operations offered as tools. None: all. Empty: none
    """

    port: int = Field(ge=1, le=65535)
    openapi: str = "/openapi.json"
    tools: list[str] | None = None

    @field_validator("openapi")
    @classmethod
    def _openapi(cls, value):
        if not value.startswith("/"):
            raise ValueError(f"'{value}' must be a path starting with '/'")
        return value

    @field_validator("tools")
    @classmethod
    def _tools(cls, value):
        for name in value or []:
            if not OPERATION_ID_RE.match(name):
                raise ValueError(
                    f"'{name}' is not an operation id: letters, digits, '_' "
                    "and '-', starting with a letter or '_'"
                )
        repeated = sorted({name for name in value or [] if value.count(name) > 1})
        if repeated:
            raise ValueError(f"listed more than once: {', '.join(repeated)}")
        return value


def instance_host(name: str) -> str:
    """Return an instance's host name on the marigold-applications network.

    The compose service name 'executor' is shared by all applications, so the
    executor compose file adds this alias.
    """
    return f"app-{name}"
