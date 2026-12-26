"""HTTPS downloads that survive a transient failure of the server or of the network."""

from __future__ import annotations

import http.client
import logging
import time
import urllib.error
import urllib.parse
import urllib.request

# Seconds to wait before each new attempt
DELAYS = (2, 5, 15, 30)

log = logging.getLogger("reference.download")


def _is_transient(error: Exception) -> bool:
    """Whether a new attempt can succeed: not for a missing or a forbidden file."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code == 429 or error.code >= 500
    return True


def fetch(url: str, timeout: float) -> bytes:
    """The content of url, tried again after each of DELAYS on a transient failure."""
    for delay in (*DELAYS, None):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return response.read()
        # OSError: HTTPError, URLError, timeouts and lost connections;
        # HTTPException: a truncated answer
        except (OSError, http.client.HTTPException) as error:
            if delay is None or not _is_transient(error):
                raise
            # Only the host: the URL can name a private repository
            log.warning("%s: %s, new attempt in %ds", urllib.parse.urlsplit(url).netloc, error, delay)
            time.sleep(delay)
    raise AssertionError("unreachable")
