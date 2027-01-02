"""Platform API client for evaluations."""

import time

from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from typing import Callable

import httpx

# Retry limit for a lost connection, 429, 502, 503 and 504, in seconds.
# Covers a restart of the platform.
RECONNECT = 120
RETRY_EVERY = 2
BUSY = {429, 502, 503, 504}

# Requests in progress at the same time, and results held in memory.
WORKERS = 8
CHUNK = 256


class SetupError(Exception):
    """Configuration or environment error. Ends the run."""


class RequestFailed(Exception):
    """Error response of the platform."""

    def __init__(self, status_code: int, text: str):
        super().__init__(f"HTTP {status_code}: {text[:500]}")
        self.status_code = status_code


class Pending(Exception):
    """A result is not available yet."""


class Lost(Exception):
    """A result is no longer stored."""


class Platform:
    """The platform's API.

    client    httpx.Client with the platform's address
    """

    def __init__(self, base: str):
        self.client = httpx.Client(base_url=base, timeout=120)

    def request(self, method: str, path: str, reconnect: float = RECONNECT, **kwargs) -> httpx.Response:
        """Send a request. Retry for up to reconnect seconds while the platform is unavailable."""
        deadline = time.monotonic() + reconnect

        while True:
            try:
                response = self.client.request(method, path, **kwargs)
                if response.status_code not in BUSY or time.monotonic() >= deadline:
                    break
            except (httpx.NetworkError, httpx.RemoteProtocolError):
                if time.monotonic() >= deadline:
                    raise
            time.sleep(RETRY_EVERY)

        if response.is_error:
            raise RequestFailed(response.status_code, response.text)
        return response

    def submit(self, type: str, name: str, fields: dict) -> str:
        """Queue a request to a model. Return its message ID.

        A request with a stored result, or already queued, is not queued again.
        """
        return self.request("POST", f"/models/{type}/{name}", json=fields).json()["message_id"]

    def result(self, message_id: str) -> dict:
        """Return {"status": "complete" or "error", "result": ...}. Raises Pending or Lost."""
        try:
            response = self.request("GET", f"/outputs/{message_id}")
        except RequestFailed as e:
            if e.status_code == 404:
                raise Lost(message_id) from None
            raise

        if response.status_code == 202:
            raise Pending(message_id)
        return response.json()


def parallel(function: Callable, items: Iterable) -> Iterator:
    """Yield function(item) for each item, in order. Holds up to CHUNK results."""
    items = iter(items)

    with ThreadPoolExecutor(WORKERS) as pool:
        while chunk := list(islice(items, CHUNK)):
            yield from pool.map(function, chunk)
