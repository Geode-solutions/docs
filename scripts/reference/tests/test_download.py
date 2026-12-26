import http.client
import io
import urllib.error

import pytest

import download

URL = "https://example.com/file"


def http_error(code):
    return urllib.error.HTTPError(URL, code, "error", None, None)


class Truncated(io.BytesIO):
    def read(self, *args):
        raise http.client.IncompleteRead(b"par")


@pytest.fixture
def serve(monkeypatch):
    """Answer the successive requests with the given bodies or errors; return the delays
    slept between them."""
    delays = []
    monkeypatch.setattr(download.time, "sleep", delays.append)

    def _serve(*answers):
        remaining = iter(answers)

        def urlopen(url, timeout):
            answer = next(remaining)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
        return delays

    return _serve


@pytest.mark.parametrize(
    "failure",
    [
        http_error(503),
        http_error(429),
        urllib.error.URLError("name resolution"),
        TimeoutError(),
        ConnectionResetError(),
        Truncated(),
    ],
    ids=repr,
)
def test_a_transient_failure_is_retried(serve, failure):
    delays = serve(failure, io.BytesIO(b"content"))
    assert download.fetch(URL, timeout=1) == b"content"
    assert delays == [download.DELAYS[0]]


def test_a_missing_file_is_not_retried(serve):
    delays = serve(http_error(404))
    with pytest.raises(urllib.error.HTTPError, match="404"):
        download.fetch(URL, timeout=1)
    assert delays == []


def test_a_lasting_failure_is_raised_after_the_last_delay(serve):
    delays = serve(*[http_error(503) for _ in range(len(download.DELAYS) + 1)])
    with pytest.raises(urllib.error.HTTPError, match="503"):
        download.fetch(URL, timeout=1)
    assert delays == list(download.DELAYS)


def test_the_retry_warning_does_not_name_the_repository(serve, caplog):
    serve(http_error(503), io.BytesIO(b"content"))
    download.fetch("https://example.com/Secret-Repo/file", timeout=1)
    assert "example.com" in caplog.text
    assert "Secret-Repo" not in caplog.text
