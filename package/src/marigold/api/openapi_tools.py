"""Conversion of OpenAPI operations to tool definitions.

Builds a tool definition from each operation of an application's OpenAPI
document, and an HTTP request from a tool's arguments. Makes no requests.

Tool arguments are a flat object of path parameters, query parameters and
JSON body fields. A body that is not an object, or that repeats a
parameter name, is a single argument named `body`.
"""

import json
import re

from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote, urlencode

METHODS = ("get", "put", "post", "delete", "patch")
SCHEMAS = "#/components/schemas/"
SEPARATOR = "__"


class ToolError(Exception):
    """An operation cannot be a tool, or its arguments are invalid."""


@dataclass(frozen=True)
class OperationTool:
    """An operation with its tool definition and HTTP request."""

    name: str
    title: str | None
    description: str
    input_schema: dict
    output_schema: dict | None
    method: str
    path: str
    path_parameters: frozenset[str]
    query_parameters: frozenset[str]
    body: str | None            # "fields", "whole", or None
    reads: bool                 # leaves what the application keeps as it was

    def request(self, arguments: dict) -> tuple[str, bytes | None]:
        """Return (path with query, JSON body) for the arguments."""
        rest = dict(arguments)
        path = self.path

        for name in self.path_parameters:
            if name not in rest:
                raise ToolError(f"missing argument '{name}'")

            value = _text(rest.pop(name))

            # Reject dot segments, which would change the path.
            if value in ("", ".", ".."):
                raise ToolError(f"'{name}' cannot be '{value}'")

            path = path.replace("{%s}" % name, quote(value, safe=""))

        query = []

        for name in sorted(self.query_parameters & rest.keys()):
            value = rest.pop(name)
            values = value if isinstance(value, list) else [value]
            query += [(name, _text(v)) for v in values if v is not None]

        if query:
            path += "?" + urlencode(query)

        if self.body == "whole":
            content = rest.pop("body", None)
        elif self.body == "fields":
            content, rest = rest, {}
        else:
            content = None

        if rest:
            raise ToolError(f"unknown argument: {', '.join(sorted(rest))}")

        return path, None if content is None else json.dumps(content).encode()


def _text(value) -> str:
    """Return a parameter value as URL text."""
    return value if isinstance(value, str) else json.dumps(value)


def _resolve(node: dict, document: dict) -> dict:
    """Resolve a component reference. Return other values unchanged."""
    seen = set()

    while "$ref" in node:
        reference = node["$ref"]

        if not reference.startswith("#/components/") or reference in seen:
            raise ToolError(f"cannot follow the reference {reference}")

        seen.add(reference)
        kind, _, name = reference.removeprefix("#/components/").partition("/")

        try:
            node = document["components"][kind][name]
        except KeyError:
            raise ToolError(f"nothing at the reference {reference}") from None

    return node


def _self_contained(schema: dict, document: dict) -> dict:
    """Return the schema with referenced definitions under $defs."""
    definitions: dict = {}

    def walk(node):
        if isinstance(node, list):
            return [walk(item) for item in node]

        if not isinstance(node, dict):
            return node

        reference = node.get("$ref")

        if isinstance(reference, str) and reference.startswith(SCHEMAS):
            name = reference.removeprefix(SCHEMAS)

            if name not in definitions:
                definitions[name] = {}      # set first: a definition may hold itself
                definitions[name] = walk(_resolve({"$ref": reference}, document))

            return {**{k: walk(v) for k, v in node.items() if k != "$ref"}, "$ref": f"#/$defs/{name}"}

        return {key: walk(value) for key, value in node.items()}

    result = walk(schema)
    return {**result, "$defs": definitions} if definitions else result


def _json_schema(content: dict | None) -> dict | None:
    """Return the JSON schema of a body or response, or None."""
    for media_type, entry in (content or {}).items():
        if media_type.partition(";")[0].strip() == "application/json":
            return entry.get("schema", {})
    return None


def _is_object(schema: dict) -> bool:
    return schema.get("type") == "object" and "properties" in schema


def _reads(method: str, operation: dict) -> bool:
    """Return True if an operation is read-only.

    Determined by the `read` or `write` tag. Without either, GET is read-only
    and other methods are not.
    """
    tags = operation.get("tags", [])

    if "write" in tags:
        return False

    return "read" in tags or method == "get"


def _output_schema(operation: dict, document: dict) -> dict | None:
    """Return the response schema if it is an object. Other types are not supported by every MCP version."""
    for status, response in sorted(operation.get("responses", {}).items()):
        if not str(status).startswith("2"):
            continue

        schema = _json_schema(_resolve(response, document).get("content"))

        if schema:
            schema = _resolve(schema, document)
            return _self_contained(schema, document) if _is_object(schema) else None

    return None


def _tool(application: str, about: str | None, short_name: str, method: str, path: str,
          shared: list, operation: dict, document: dict) -> OperationTool:
    properties, required = {}, []
    places: dict[str, set] = {"path": set(), "query": set()}

    # Operation parameters override path-level ones.
    parameters = [_resolve(p, document) for p in [*shared, *operation.get("parameters", [])]]
    parameters = {(p["in"], p["name"]): p for p in parameters}

    for (place, name), parameter in parameters.items():
        # Header and cookie parameters are not exposed.
        if place not in places:
            continue

        schema = dict(parameter.get("schema", {}))

        if parameter.get("description"):
            schema.setdefault("description", parameter["description"])

        properties[name] = schema
        places[place].add(name)

        if parameter.get("required"):
            required.append(name)

    body = None
    request_body = operation.get("requestBody")

    if request_body:
        request_body = _resolve(request_body, document)
        schema = _json_schema(request_body.get("content"))

        if schema is None:
            raise ToolError("its request body is not JSON")

        resolved = _resolve(schema, document)

        if _is_object(resolved) and not resolved["properties"].keys() & properties.keys():
            body = "fields"
            properties.update(resolved["properties"])
            required += resolved.get("required", [])
        else:
            if "body" in properties:
                raise ToolError("it has a parameter called 'body' beside its request body")

            body = "whole"
            properties["body"] = schema
            required += ["body"] if request_body.get("required") else []

    input_schema = {"type": "object", "properties": properties}

    if required:
        input_schema["required"] = required

    title = operation.get("summary")
    description = operation.get("description") or title or f"{method.upper()} {path}"

    if about:
        description += f"\n\nPart of {application}: {about}"

    return OperationTool(
        name=f"{application}{SEPARATOR}{short_name}",
        title=title,
        description=description,
        input_schema=_self_contained(input_schema, document),
        output_schema=_output_schema(operation, document),
        method=method.upper(),
        path=path,
        path_parameters=frozenset(places["path"]),
        query_parameters=frozenset(places["query"]),
        body=body,
        reads=_reads(method, operation),
    )


def _short_name(method: str, path: str, operation: dict) -> str:
    """Return a valid tool name for an operation.

    Uses the function name of a FastAPI-generated ID
    (count_words_count_words_post). Without an ID, uses method and path.
    """
    place = re.sub(r"\W", "_", path)
    name = operation.get("operationId") or f"{method}{place}"
    name = name.removesuffix(f"{place}_{method}") or name
    return re.sub(r"[^A-Za-z0-9_-]", "_", name).strip("_") or method


def operation_tools(
    application: str, about: str | None, offered: list[str] | None, document: dict
) -> tuple[list[OperationTool], list[str]]:
    """Return (tools, problems) for the offered operations.

    offered lists function names or operation IDs. None selects every
    operation, in document order.
    """
    found = [
        (_short_name(method, path, operation), method, path, item.get("parameters", []), operation)
        for path, item in document.get("paths", {}).items()
        for method, operation in item.items()
        if method in METHODS
    ]

    # Duplicate function names keep their full operation IDs.
    uses = Counter(name for name, *_ in found)
    operations = {}
    ids = {}

    for name, method, path, shared, operation in found:
        operation_id = operation.get("operationId")

        if uses[name] > 1:
            name = re.sub(r"[^A-Za-z0-9_-]", "_", operation_id or f"{method}{path}")

        operations[name] = (method, path, shared, operation)
        ids[operation_id] = name

    tools, problems = [], []

    for wanted in operations if offered is None else offered:
        name = wanted if wanted in operations else ids.get(wanted)

        if name is None:
            problems.append(f"no operation '{wanted}' in its OpenAPI document")
            continue

        try:
            tools.append(_tool(application, about, name, *operations[name], document))
        except ToolError as e:
            problems.append(f"'{wanted}' cannot be a tool: {e}")

    return tools, problems
