"""An application's operations as tools.

An application describes its HTTP API in an OpenAPI document. An
operation there is one method on one path, such as POST /count-words.
This module turns each into a tool definition, and a tool's arguments
back into the HTTP request they stand for. It reads documents and makes
no requests.

A tool's arguments are the operation's path and query parameters with
the fields of its JSON body beside them, since a model fills in one flat
object more reliably than a nested one. A body that is not an object, or
that repeats a parameter's name, is one argument called `body`.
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
    """An operation that cannot be a tool, or arguments that do not fit it."""


@dataclass(frozen=True)
class OperationTool:
    """One operation, as a tool and as an HTTP request."""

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
        """(path with query, JSON body) for these arguments."""
        rest = dict(arguments)
        path = self.path

        for name in self.path_parameters:
            if name not in rest:
                raise ToolError(f"missing argument '{name}'")

            value = _text(rest.pop(name))

            # A dot segment would turn the path into another operation's.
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
    """A parameter's value as it is written in a URL."""
    return value if isinstance(value, str) else json.dumps(value)


def _resolve(node: dict, document: dict) -> dict:
    """What a reference to a component stands for; anything else unchanged."""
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
    """The schema with every definition it refers to under $defs."""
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
    """The schema of the JSON form of a body or an answer, if it has one."""
    for media_type, entry in (content or {}).items():
        if media_type.partition(";")[0].strip() == "application/json":
            return entry.get("schema", {})
    return None


def _is_object(schema: dict) -> bool:
    return schema.get("type") == "object" and "properties" in schema


def _reads(method: str, operation: dict) -> bool:
    """Whether an operation only reads. Its tags say, `read` or `write`,
    since a search is often a POST. With neither tag, a GET reads and
    anything else may write."""
    tags = operation.get("tags", [])

    if "write" in tags:
        return False

    return "read" in tags or method == "get"


def _output_schema(operation: dict, document: dict) -> dict | None:
    """The answer's schema when it is an object, which is the one kind
    every version of the protocol accepts."""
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

    # An operation's own parameter replaces a shared one of the same name.
    parameters = [_resolve(p, document) for p in [*shared, *operation.get("parameters", [])]]
    parameters = {(p["in"], p["name"]): p for p in parameters}

    for (place, name), parameter in parameters.items():
        # Headers and cookies are the platform's and the caller's business.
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
    """What to call an operation, in the characters a tool name allows.

    FastAPI makes an id from the function's name, the path and the
    method: count_words_count_words_post. The function's name is enough.
    An operation with no id is named after its method and path.
    """
    place = re.sub(r"\W", "_", path)
    name = operation.get("operationId") or f"{method}{place}"
    name = name.removesuffix(f"{place}_{method}") or name
    return re.sub(r"[^A-Za-z0-9_-]", "_", name).strip("_") or method


def operation_tools(
    application: str, about: str | None, offered: list[str] | None, document: dict
) -> tuple[list[OperationTool], list[str]]:
    """The tools for the offered operations, and a problem for each that
    has none. offered holds names or operation ids, and None is every
    operation, in the document's order."""
    found = [
        (_short_name(method, path, operation), method, path, item.get("parameters", []), operation)
        for path, item in document.get("paths", {}).items()
        for method, operation in item.items()
        if method in METHODS
    ]

    # Two functions of one name keep their full ids, which differ.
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
