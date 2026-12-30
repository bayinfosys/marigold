"""The fetch step: a dataset's file, by way of the fetch application.

Marigold downloads no data itself. The fetch application, from the
standard library, is what reaches the internet.
"""

import sys

from pathlib import Path

import httpx

from marigold.evals.application import SetupError

PATH = "/apps/fetch/api/fetch"

# Times a file is asked for, when it stops part way.
TRIES = 3


def ask(client: httpx.Client, url: str, sha256: str, target: Path) -> None:
    """Write the file at url to target, whole or not at all."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    print(f"  fetching {url}", file=sys.stderr, flush=True)

    try:
        for attempt in range(1, TRIES + 1):
            try:
                with client.stream("POST", PATH, json={"urls": [url], "sha256": sha256}) as answer:
                    if answer.is_error:
                        answer.read()
                        raise SetupError(refusal(answer))
                    with open(part, "wb") as f:
                        for block in answer.iter_bytes():
                            f.write(block)
                part.rename(target)
                return
            except httpx.TransportError as e:
                if attempt == TRIES:
                    raise SetupError(
                        f"{url} stopped part way {TRIES} times ({e}). "
                        "marigold application logs fetch says why"
                    ) from None
    finally:
        part.unlink(missing_ok=True)


def refusal(answer: httpx.Response) -> str:
    """What to do about an answer that is not the file. The application's
    own has a detail; any other is the platform's, for want of it."""
    try:
        body = answer.json()
    except ValueError:
        body = {}

    if detail := body.get("detail"):
        return str(detail)

    if answer.status_code == 404:
        return (
            "the fetch application gets files from the internet, and is not installed. "
            "It is in the standard library: marigold application install fetch, "
            "then marigold application start fetch"
        )
    if answer.status_code == 502:
        return "the fetch application is not running: marigold application start fetch"

    return f"the fetch application answered HTTP {answer.status_code}: {answer.text[:300]}"
