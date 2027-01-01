"""Installed applications and request forwarding.

GET /apps lists the application catalogue, written by the cache
container. Status is determined per request on the applications network.

    /apps/<name>/api/...   forwarded to the application's endpoint
    /apps/<name>/          forwarded to the endpoint's root (web page)

Requests and responses are streamed, with the application's status codes
and headers. Forwarding fails when the application is silent for
ANSWER_TIMEOUT seconds; submit long work as jobs.
"""

import asyncio
import logging

from urllib.parse import quote

import httpx

from fastapi import APIRouter, Request, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, StreamingResponse

from marigold.api.auth import apikey_auth

from marigold.core.catalogue import get_all_applications, get_application
from marigold.core.db_models import ApplicationCatalogueItem
from marigold.core.instances import instance_host
from marigold.core.responses import ApiError, ApplicationState, ApplicationSummary

logger = logging.getLogger(__name__)

router = APIRouter()

FORWARDED_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]

# Hop-by-hop headers (RFC 9110, 7.6.1). Not forwarded, nor are those named
# by a Connection header.
HOP_BY_HOP = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"proxy-connection", b"te", b"trailer", b"transfer-encoding", b"upgrade",
}

# Hop count, for loop detection. Incremented on each forward; applications
# pass it on when calling other applications.
HOPS_HEADER = "x-marigold-hops"
MAX_HOPS = 4

# Response headers set by the API server.
SERVER_WRITTEN = {b"date", b"server"}

# Timeout for name resolution and for connection in a status check, in
# seconds.
STATUS_TIMEOUT = 2

# Timeout for a forwarded request, in seconds: to the start of the response
# and between chunks.
ANSWER_TIMEOUT = 30


async def application_status(item: ApplicationCatalogueItem) -> ApplicationState:
    """Return running, stopped or unavailable.

    stopped       the instance name does not resolve: no container runs
    unavailable   the container runs and its port refuses connections
    running       the port accepts connections, or no endpoint is declared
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
async def application_list(request: Request, user=Security(apikey_auth)) -> list[ApplicationSummary]:
    """List the installed applications and their status."""
    items = await run_in_threadpool(
        get_all_applications,
        request.app.state.table_backend, request.app.state.applications_table,
    )
    statuses = await asyncio.gather(*(application_status(item) for item in items))

    return [
        ApplicationSummary(
            name=item.name,
            version=item.version,
            description=item.description,
            status=status,
            api=f"/apps/{item.name}/api" if item.endpoint else None,
            tools=item.endpoint.tools if item.endpoint else [],
        )
        for item, status in zip(items, statuses)
    ]


def instances_client() -> httpx.AsyncClient:
    """Return the client for forwarded requests. Ignores proxy environment variables."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(ANSWER_TIMEOUT, connect=5),
        limits=httpx.Limits(max_connections=None),
        trust_env=False,
    )


def _end_to_end(headers) -> list[tuple[bytes, bytes]]:
    """Return the end-to-end headers, including repeated ones."""
    headers = [(name.lower(), value) for name, value in headers]
    dropped = set(HOP_BY_HOP)

    for name, value in headers:
        if name == b"connection":
            dropped |= {token.strip().lower() for token in value.split(b",")}

    return [(name, value) for name, value in headers if name not in dropped]


def next_hop(headers) -> int:
    """Return the request's hop count plus one. Invalid values count as 0."""
    value = headers.get(HOPS_HEADER, "0")
    return (int(value) if value.isascii() and value.isdigit() else 0) + 1


@router.api_route("/apps/{name}", methods=["GET", "HEAD"], include_in_schema=False)
async def page_without_slash(name: str):
    # Relative redirect, valid behind a proxy. The trailing slash is required
    # for relative links in the page.
    return RedirectResponse(f"{quote(name, safe='')}/")


@router.api_route("/apps/{name}/", methods=["GET", "HEAD"], include_in_schema=False)
async def page(request: Request, name: str, user=Security(apikey_auth)):
    """Forward to the application's web page."""
    return await pass_on(request, name, b"/")


@router.api_route("/apps/{name}/api", methods=FORWARDED_METHODS, include_in_schema=False)
@router.api_route("/apps/{name}/api/{path:path}", methods=FORWARDED_METHODS, include_in_schema=False)
async def forward(request: Request, name: str, user=Security(apikey_auth)):
    # Use the raw path to preserve an encoded '/'. Segments: '', 'apps',
    # name, 'api', rest.
    rest = request.scope["raw_path"].split(b"/", 4)[4:]
    return await pass_on(request, name, b"/" + b"".join(rest))


async def pass_on(request: Request, name: str, target: bytes):
    """Forward a request to a path of the application and return its response."""
    item = await run_in_threadpool(
        get_application, request.app.state.table_backend, request.app.state.applications_table, name
    )

    if item is None:
        raise ApiError(404, f"no application '{name}' is installed on this host")

    if item.endpoint is None:
        raise ApiError(501, f"application '{name}' declares no endpoint")

    hops = next_hop(request.headers)

    if hops > MAX_HOPS:
        raise ApiError(508, f"this request has been through {MAX_HOPS} applications already")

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
        # Built directly to avoid the client's default headers.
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
        raise ApiError(
            504, f"application '{name}' did not answer within {ANSWER_TIMEOUT} seconds"
        )
    except httpx.TransportError as e:
        logger.warning("forwarding to '%s' failed: %s: %s", name, type(e).__name__, e)
        raise ApiError(502, f"application '{name}' is not answering")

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
