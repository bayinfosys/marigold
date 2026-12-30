"""The fetch step: a dataset's file, from its url."""

import sys
import time

from pathlib import Path

import httpx

from marigold.evals.application import SetupError

# Tries at a download whose server fails or cannot be reached.
ATTEMPTS = 3


def download(url: str, target: Path) -> None:
    """Write what is at url to target, whole or not at all."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    print(f"  downloading {url}", file=sys.stderr, flush=True)

    try:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
                    response.raise_for_status()
                    with open(part, "wb") as f:
                        for chunk in response.iter_bytes():
                            f.write(chunk)
                part.rename(target)
                return
            except httpx.HTTPError as e:
                status = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
                if attempt == ATTEMPTS or (status and status < 500):
                    reason = f"HTTP {status}" if status else str(e) or type(e).__name__
                    raise SetupError(f"could not download {url}: {reason}") from None
                time.sleep(2 ** attempt)
    finally:
        part.unlink(missing_ok=True)
