"""The application under evaluation, as a program calls it."""

import time

from urllib.parse import quote

import httpx

# A model may have to load, or to finish for someone else, first.
PATIENCE = 1800
RETRY_EVERY = 3
BUSY = {429, 503, 504}

METHODS = ("get", "post", "put", "patch", "delete")


class SetupError(Exception):
    """The evaluation cannot be run as it is written."""


class RequestFailed(Exception):
    """An answer that says the request failed."""


class Application:
    """call() reaches the application's own API, by the name of an
    operation. model() reaches a model, for an application that has no
    API of its own and is its models."""

    def __init__(self, platform: str, name: str, key: str = "", client: httpx.Client | None = None):
        self.name, self.key = name, key
        self.client = client or httpx.Client(base_url=platform, timeout=120)
        self.base = f"/apps/{name}/api"
        self._document: dict | None = None

    def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """One request, repeated while the answer is that something is busy."""
        deadline = time.monotonic() + PATIENCE

        while True:
            response = self.client.request(method, path, **kwargs)

            if response.status_code not in BUSY or time.monotonic() > deadline:
                break
            time.sleep(RETRY_EVERY)

        if response.is_error:
            raise RequestFailed(f"HTTP {response.status_code}: {response.text[:500]}")
        return response

    # -- the application's own API ------------------------------------------

    @property
    def document(self) -> dict:
        """The application's OpenAPI document."""
        if self._document is None:
            try:
                self._document = self.request("GET", f"{self.base}/openapi.json").json()
            except (RequestFailed, httpx.HTTPError) as e:
                raise SetupError(
                    f"{self.name} does not answer ({e}). It has to be running: "
                    f"marigold application start {self.name}"
                ) from None
        return self._document

    def operation(self, name: str) -> tuple[str, str, dict]:
        """(method, path, operation) for an operation id. FastAPI makes an
        id of the function's name, the path and the method; the function's
        name is enough here."""
        found, names = [], []

        for path, item in self.document.get("paths", {}).items():
            for method in METHODS:
                if method not in item:
                    continue

                id = item[method].get("operationId", "")
                made = name + "".join(c if c.isalnum() else "_" for c in path) + "_" + method
                names.append(id)

                if id in (name, made):
                    found.append((method, path, item[method]))

        if len(found) != 1:
            raise SetupError(
                f"{self.name} has {len(found) or 'no'} operations called '{name}'; "
                f"it has: {', '.join(sorted(names))}"
            )
        return found[0]

    def _parts(self, name: str) -> tuple[str, str, dict[str, str]]:
        """(method, path, {field: path|query|body}) for an operation."""
        method, path, operation = self.operation(name)
        places = {
            p["name"]: p["in"] for p in operation.get("parameters", []) if p["in"] in ("path", "query")
        }
        body = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})

        if "$ref" in body:
            node = self.document
            for part in body["$ref"].removeprefix("#/").split("/"):
                node = node[part]
            body = node

        return method, path, {**{field: "body" for field in body.get("properties", {})}, **places}

    def accepts(self, name: str) -> set[str]:
        """The fields an operation takes. An API usually ignores a field
        it does not know, and then every model would score the same."""
        return set(self._parts(name)[2])

    def call(self, name: str, /, **fields):
        """Call an operation. Each field goes where the operation takes
        it: the path, the query or the body."""
        method, path, places = self._parts(name)

        if unknown := sorted(set(fields) - set(places)):
            raise SetupError(
                f"{self.name}'s {name} takes no {', '.join(unknown)}; it takes: {', '.join(sorted(places))}"
            )

        sent: dict[str, dict] = {"path": {}, "query": {}, "body": {}}
        for field, value in fields.items():
            sent[places[field]][field] = value

        for field, value in sent["path"].items():
            path = path.replace("{%s}" % field, quote(str(value), safe=""))

        response = self.request(
            method.upper(), self.base + path, params=sent["query"],
            json=sent["body"] if "body" in places.values() else None,
        )
        return response.json() if response.content else None

    # -- a model by itself --------------------------------------------------

    def model(self, type: str, name: str, /, **fields) -> dict:
        """What a model makes of a request, its usage included.

        The evaluation's key goes along as the nonce. The platform knows a
        request by the model's name and the body; with the key, a change
        of the host's settings is a new request, and an evaluation that
        was interrupted finds what it had.
        """
        if type == "instruct" and "prompt" in fields:
            fields["messages"] = [{"role": "user", "content": fields.pop("prompt")}]

        body = {**fields, "application_id": self.name, "nonce": self.key}
        id = self.request("POST", f"/models/{type}/{name}", json=body).json()["message_id"]
        deadline = time.monotonic() + PATIENCE

        while time.monotonic() < deadline:
            answer = self.request("GET", f"/outputs/{id}").json()
            if answer.get("status") == "complete":
                return answer["result"]
            if answer.get("status") == "error":
                raise RequestFailed(str((answer.get("result") or {}).get("error") or answer))
            time.sleep(0.2)

        raise RequestFailed(f"no output after {PATIENCE} s")
