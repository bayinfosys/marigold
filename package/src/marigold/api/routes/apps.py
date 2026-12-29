"""Application routes: what is installed here, and the way to it.

The application catalogue says what is installed and what each
application serves; the cache container writes it. Nothing records an
application starting or stopping. Its status is what can be seen, as
the question is asked, on the applications network, which the API
shares with every instance.

/apps/<name>/api/... is forwarded to the instance's endpoint, and
/apps/<name>/ to the endpoint's root, for an application with a web page.
Requests and responses pass through as streams, unread, with the application's
own status codes and headers. This is for quick answers: an application
silent for ANSWER_TIMEOUT is given up on, and long work belongs in the
queue, as model jobs do.
"""

import asyncio
import logging

from urllib.parse import quote

import httpx

from fastapi import APIRouter, Request, Security
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from marigold.api.auth import apikey_auth

from marigold.core.catalogue import get_all_applications, get_application
from marigold.core.db_models import ApplicationCatalogueItem
from marigold.core.instances import instance_host

logger = logging.getLogger(__name__)

router = APIRouter()

FORWARDED_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]

# Headers about one connection, which a proxy does not pass on (RFC
# 9110, 7.6.1), with those a Connection header names.
HOP_BY_HOP = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"proxy-connection", b"te", b"trailer", b"transfer-encoding", b"upgrade",
}

# How many applications a request has been through. The platform adds one
# as it hands a request to an application, and an application that calls
# another passes the header on, so a loop between them ends.
HOPS_HEADER = "x-marigold-hops"
MAX_HOPS = 4

# Response headers the API's own server writes.
SERVER_WRITTEN = {b"date", b"server"}

# Seconds allowed for each step of a status check. Both are local, and
# a host with no DNS server of its own must not hold the answer up.
STATUS_TIMEOUT = 2

# Seconds a forwarded request waits for the application to say anything:
# the start of its answer, or the next part of one.
ANSWER_TIMEOUT = 30


async def application_status(item: ApplicationCatalogueItem) -> str:
    """running, stopped, or unavailable.

    Docker resolves an instance's name only while its container runs, so
    an application that was never started is stopped.
    An instance with an endpoint is running once its port accepts a
    connection, and unavailable until then.
    """
    host = instance_host(item.name)
    port = item.endpoint.port if item.endpoint else None

    try:
        await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, port), STATUS_TIMEOUT
        )
    except (OSError, TimeoutError):
        return "stopped"

    if port is None:
        return "running"

    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), STATUS_TIMEOUT)
    except (OSError, TimeoutError):
        return "unavailable"

    writer.close()
    return "running"


@router.get("/apps")
async def application_list(request: Request, user=Security(apikey_auth)):
    items = get_all_applications(
        request.app.state.table_backend, request.app.state.applications_table
    )
    statuses = await asyncio.gather(*(application_status(item) for item in items))

    return JSONResponse(
        status_code=200,
        content=[
            {
                "name": item.name,
                "version": item.version,
                "description": item.description,
                "status": status,
                "api": f"/apps/{item.name}/api" if item.endpoint else None,
                "tools": item.endpoint.tools if item.endpoint else [],
            }
            for item, status in zip(items, statuses)
        ],
    )


def instances_client() -> httpx.AsyncClient:
    """The client requests are forwarded with.

    Proxy settings in the environment are for the internet, so they are
    left out.
    """
    return httpx.AsyncClient(
        timeout=httpx.Timeout(ANSWER_TIMEOUT, connect=5),
        limits=httpx.Limits(max_connections=None),
        trust_env=False,
    )


def _end_to_end(headers) -> list[tuple[bytes, bytes]]:
    """The headers a proxy passes on, repeated ones included."""
    headers = [(name.lower(), value) for name, value in headers]
    dropped = set(HOP_BY_HOP)

    for name, value in headers:
        if name == b"connection":
            dropped |= {token.strip().lower() for token in value.split(b",")}

    return [(name, value) for name, value in headers if name not in dropped]


def next_hop(headers) -> int:
    """This request's hop count with one added. An unreadable one is 0."""
    value = headers.get(HOPS_HEADER, "0")
    return (int(value) if value.isascii() and value.isdigit() else 0) + 1


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"status": "error", "message": message}
    )


@router.api_route("/apps/{name}", methods=["GET", "HEAD"], include_in_schema=False)
async def page_without_slash(name: str):
    # Relative, so that it holds behind any proxy. The slash is what makes
    # the page's own relative addresses start at /apps/<name>/.
    return RedirectResponse(f"{quote(name, safe='')}/")


@router.api_route("/apps/{name}/", methods=["GET", "HEAD"], include_in_schema=False)
async def page(request: Request, name: str, user=Security(apikey_auth)):
    """An application's web page: what its endpoint serves at /."""
    return await pass_on(request, name, b"/")


@router.api_route("/apps/{name}/api", methods=FORWARDED_METHODS, include_in_schema=False)
@router.api_route("/apps/{name}/api/{path:path}", methods=FORWARDED_METHODS, include_in_schema=False)
async def forward(request: Request, name: str, user=Security(apikey_auth)):
    # The path as sent, so that an encoded '/' stays encoded:
    # '', 'apps', name, 'api', and the rest when there is any.
    rest = request.scope["raw_path"].split(b"/", 4)[4:]
    return await pass_on(request, name, b"/" + b"".join(rest))


async def pass_on(request: Request, name: str, target: bytes):
    """The application's answer to a request for target, a path of its own."""
    item = get_application(
        request.app.state.table_backend, request.app.state.applications_table, name
    )

    if item is None:
        return _error(404, f"no application '{name}' is installed on this host")

    if item.endpoint is None:
        return _error(501, f"application '{name}' declares no endpoint")

    hops = next_hop(request.headers)

    if hops > MAX_HOPS:
        return _error(508, f"this request has been through {MAX_HOPS} applications already")

    if request.scope["query_string"]:
        target += b"?" + request.scope["query_string"]

    headers = [
        (key, value) for key, value in _end_to_end(request.headers.raw)
        if key not in (b"x-forwarded-prefix", HOPS_HEADER.encode())
    ]
    headers.append((b"x-forwarded-prefix", f"/apps/{item.name}/api".encode()))
    headers.append((HOPS_HEADER.encode(), str(hops).encode()))

    has_body = "content-length" in request.headers or "transfer-encoding" in request.headers

    try:
        # Built directly: the client would add headers of its own.
        upstream = await request.app.state.instances_client.send(
            httpx.Request(
                request.method,
                httpx.URL(
                    scheme="http",
                    host=instance_host(item.name),
                    port=item.endpoint.port,
                    raw_path=target,
                ),
                headers=headers,
                content=request.stream() if has_body else None,
            ),
            stream=True,
        )
    except httpx.ReadTimeout:
        return _error(
            504, f"application '{name}' did not answer within {ANSWER_TIMEOUT} seconds"
        )
    except httpx.TransportError as e:
        logger.warning("forwarding to '%s' failed: %s: %s", name, type(e).__name__, e)
        return _error(502, f"application '{name}' is not answering")

    async def body():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    response = StreamingResponse(body(), status_code=upstream.status_code)
    response.raw_headers = [
        (key, value) for key, value in _end_to_end(upstream.headers.raw)
        if key not in SERVER_WRITTEN
    ]
    return response
