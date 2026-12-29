"""The host as an MCP server: /mcp.

Its tools are the operations of running applications, named
<application>__<operation>. An application's manifest may narrow them
with `tools`. Nothing about them is stored: each listing asks every running application for
its OpenAPI document, so an application's tools appear when it starts
and go when it stops.

Calls are for quick answers, under the same limit as forwarded requests.

`/mcp?apps=a,b` offers the tools of those applications alone, which
keeps the list short for a small model. `/mcp?access=read` offers the
tools that only read. Both hold for calls as they do for the list.

The protocol, in its current stateless form and the earlier ones, is the
official library's. Server state is one HTTP client, so any API process
can answer any request.
"""

import asyncio
import base64
import logging

from dataclasses import dataclass

import httpx

from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp_types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ImageContent,
    ListToolsResult,
    TextContent,
    Tool,
    ToolAnnotations,
)

from marigold.api.openapi_tools import SEPARATOR, OperationTool, ToolError, operation_tools
from marigold.api.routes.apps import (
    ANSWER_TIMEOUT,
    HOPS_HEADER,
    MAX_HOPS,
    application_status,
    next_hop,
)

from marigold.core.catalogue import get_all_applications, get_application
from marigold.core.db_models import ApplicationCatalogueItem
from marigold.core.instances import instance_host

logger = logging.getLogger(__name__)

# Seconds to wait for an application to describe itself. One that is
# slow is left out of the list, so it does not hold up the others.
DOCUMENT_TIMEOUT = 5

INSTRUCTIONS = (
    "These tools belong to applications running on this Marigold host. "
    "A tool's name starts with its application's."
)

# A browser sends Origin; other clients do not. Pages served from this
# machine may use /mcp and other websites may not, which is what stops a
# website from reaching a server on localhost.
SECURITY = TransportSecuritySettings(
    validate_host=False,
    allowed_origins=[
        f"{scheme}://{host}{port}"
        for scheme in ("http", "https")
        for host in ("localhost", "127.0.0.1", "[::1]")
        for port in ("", ":*")
    ],
)


def _base_url(item: ApplicationCatalogueItem) -> str:
    return f"http://{instance_host(item.name)}:{item.endpoint.port}"


@dataclass(frozen=True)
class Scope:
    """What an address offers: /mcp?apps=a,b&access=read."""

    apps: frozenset[str]        # every application when empty
    read_only: bool

    @classmethod
    def of(cls, query) -> "Scope":
        """From the query string. Whatever is not understood is refused: a
        misspelt limit would otherwise be no limit."""
        unknown = sorted(set(query) - {"apps", "access"})

        if unknown:
            raise MCPError(
                INVALID_PARAMS, f"/mcp takes 'apps' and 'access', and was given '{unknown[0]}'"
            )

        access = query.getlist("access")

        if access not in ([], ["read"]):
            raise MCPError(INVALID_PARAMS, "'access' is 'read', or is left out")

        apps = {name for value in query.getlist("apps") for name in value.split(",") if name}
        return cls(frozenset(apps), bool(access))

    def holds_app(self, name: str) -> bool:
        return not self.apps or name in self.apps

    def holds(self, tool: OperationTool) -> bool:
        return tool.reads or not self.read_only


async def _tools(state, item: ApplicationCatalogueItem) -> tuple[list[OperationTool], list[str]]:
    """One application's tools, and what is wrong with the others."""
    try:
        response = await state.instances_client.get(
            _base_url(item) + item.endpoint.openapi, timeout=DOCUMENT_TIMEOUT
        )
        response.raise_for_status()
        return operation_tools(
            item.name, item.description, item.endpoint.tools, response.json()
        )
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [], [f"no tools, reading its OpenAPI document: {type(e).__name__}: {e}"]


def _definition(tool: OperationTool) -> Tool:
    return Tool(
        name=tool.name,
        title=tool.title,
        description=tool.description,
        input_schema=tool.input_schema,
        output_schema=tool.output_schema,
        annotations=ToolAnnotations(read_only_hint=tool.reads),
    )


def _failure(message: str) -> CallToolResult:
    """A failure the model is shown, so that it can try something else."""
    return CallToolResult(content=[TextContent(type="text", text=message)], is_error=True)


def _result(tool: OperationTool, response: httpx.Response) -> CallToolResult:
    media_type = response.headers.get("content-type", "").partition(";")[0].strip()

    if response.status_code >= 400:
        return _failure(f"HTTP {response.status_code}: {response.text}")

    if media_type.startswith("image/"):
        data = base64.b64encode(response.content).decode()
        return CallToolResult(content=[ImageContent(type="image", data=data, mime_type=media_type)])

    if media_type != "application/json" and not media_type.startswith("text/") and response.content:
        return _failure(f"the answer is {media_type or 'of no stated type'}, which a tool cannot return")

    structured = None

    if tool.output_schema and media_type == "application/json":
        try:
            structured = response.json()
        except ValueError:
            return _failure("the application sent an answer that is not valid JSON")

    return CallToolResult(
        content=[TextContent(type="text", text=response.text)], structured_content=structured
    )


def create_mcp(state, version: str) -> StreamableHTTPSessionManager:
    """The MCP endpoint. state is the API's: its catalogue and client."""

    async def list_tools(ctx, params) -> ListToolsResult:
        scope = Scope.of(ctx.request.query_params)
        items = [
            item
            for item in get_all_applications(state.table_backend, state.applications_table)
            if item.endpoint and item.endpoint.tools != [] and scope.holds_app(item.name)
        ]
        statuses = await asyncio.gather(*(application_status(item) for item in items))
        items = [item for item, status in zip(items, statuses) if status == "running"]
        definitions = []

        for item, (tools, problems) in zip(
            items, await asyncio.gather(*(_tools(state, item) for item in items))
        ):
            definitions += [_definition(tool) for tool in tools if scope.holds(tool)]

            # An operation that nobody listed may well not suit a tool.
            level = logging.WARNING if item.endpoint.tools else logging.INFO

            for problem in problems:
                logger.log(level, "application '%s': %s", item.name, problem)

        return ListToolsResult(tools=definitions)

    async def call_tool(ctx, params: CallToolRequestParams) -> CallToolResult:
        scope = Scope.of(ctx.request.query_params)

        # Application names hold no underscore, so the first separator is it.
        name, _, _ = params.name.partition(SEPARATOR)
        item = get_application(state.table_backend, state.applications_table, name)
        offered = item and item.endpoint and scope.holds_app(name)
        tools, _ = await _tools(state, item) if offered else ([], [])
        tool = next((tool for tool in tools if tool.name == params.name), None)

        if tool is None:
            raise MCPError(INVALID_PARAMS, f"no tool '{params.name}' at this address")

        if not scope.holds(tool):
            raise MCPError(
                INVALID_PARAMS, f"'{params.name}' can change data, and this address only reads"
            )

        hops = next_hop(ctx.request.headers)

        if hops > MAX_HOPS:
            return _failure(f"this call has been through {MAX_HOPS} applications already")

        headers = {
            HOPS_HEADER: str(hops),
            "x-forwarded-prefix": f"/apps/{name}/api",
        }

        if "x-user-id" in ctx.request.headers:
            headers["x-user-id"] = ctx.request.headers["x-user-id"]

        try:
            path, content = tool.request(params.arguments or {})
        except ToolError as e:
            return _failure(str(e))

        if content is not None:
            headers["content-type"] = "application/json"

        try:
            response = await state.instances_client.request(
                tool.method, _base_url(item) + path, content=content, headers=headers
            )
        except httpx.ReadTimeout:
            return _failure(f"'{name}' did not answer within {ANSWER_TIMEOUT} seconds")
        except httpx.TransportError as e:
            logger.warning("calling '%s' failed: %s: %s", params.name, type(e).__name__, e)
            return _failure(f"'{name}' is not answering")

        return _result(tool, response)

    server = Server(
        "marigold",
        version=version,
        title="Marigold",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )

    return StreamableHTTPSessionManager(
        server, json_response=True, stateless=True, security_settings=SECURITY
    )


class McpEndpoint:
    """/mcp as an ASGI application, for the session manager in app.state."""

    async def __call__(self, scope, receive, send) -> None:
        await scope["app"].state.mcp.handle_request(scope, receive, send)
