"""Instances: what a running application offers.

Endpoint is what an application's code listens on. An application
declares it in marigold.toml, as [application.endpoint].
"""

import re

from pydantic import BaseModel, Field, field_validator

OPERATION_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


class Endpoint(BaseModel):
    """The HTTP API an instance serves.

    port     the port the code listens on inside its container
    openapi  the path of its OpenAPI document
    tools    the operations offered as tools: every one when it is left
             out, those listed when it is given, none when it is empty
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
    """The instance's host name on the marigold-applications network.

    Every application's compose service is called 'executor', so that
    name is shared; the executor compose file adds this one.
    """
    return f"app-{name}"
