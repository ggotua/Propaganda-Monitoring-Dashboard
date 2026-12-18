"""D-052: the fetcher maps HTTP 429/503 to :class:`RateLimitError` and reads ``Retry-After``.

The backfill circuit breaker can only tell a rate block apart from a permission block if the fetcher raises
a distinct error for it, and it can only honour the origin's ``Retry-After`` if the fetcher parses it. These
tests pin both, over a patched ``urlopen`` so nothing touches the network.
"""

from __future__ import annotations

import email.message
import urllib.error

import pytest

from gtaf.domain.web import HttpBlockedError, RateLimitError
from gtaf.infrastructure.web_fetch import BrowserFetcher

URL = "https://rustavi2.ge/ka/news/373642"


def _http_error(code: int, *, retry_after: str | None = None) -> urllib.error.HTTPError:
    """Build an ``HTTPError`` carrying an optional ``Retry-After`` header."""
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(URL, code, "boom", headers, None)


def _raise(monkeypatch: pytest.MonkeyPatch, error: urllib.error.HTTPError) -> None:
    """Make ``urllib.request.urlopen`` raise ``error`` for the duration of the test."""

    def raise_error(*_args: object, **_kwargs: object) -> None:
        raise error

    monkeypatch.setattr("urllib.request.urlopen", raise_error)


def test_429_becomes_rate_limit_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429 with a delta-seconds Retry-After becomes a RateLimitError carrying that number."""
    _raise(monkeypatch, _http_error(429, retry_after="120"))

    with pytest.raises(RateLimitError) as excinfo:
        BrowserFetcher(delay_s=0.0).get(URL)

    assert excinfo.value.status == 429
    assert excinfo.value.retry_after == 120


def test_503_becomes_rate_limit_without_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 503 is a rate block too; with no header, retry_after is None rather than a guess."""
    _raise(monkeypatch, _http_error(503))

    with pytest.raises(RateLimitError) as excinfo:
        BrowserFetcher(delay_s=0.0).get(URL)

    assert excinfo.value.status == 503
    assert excinfo.value.retry_after is None


def test_403_is_a_block_not_a_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 403 stays a permission block: it must not arm a cooldown the way a 429/503 does."""
    _raise(monkeypatch, _http_error(403))

    with pytest.raises(HttpBlockedError) as excinfo:
        BrowserFetcher(delay_s=0.0).get(URL)

    assert not isinstance(excinfo.value, RateLimitError)
    assert excinfo.value.retry_after is None


def test_retry_after_http_date_is_converted(monkeypatch: pytest.MonkeyPatch) -> None:
    """An HTTP-date Retry-After is read without crashing and yields a non-negative number of seconds."""
    _raise(monkeypatch, _http_error(429, retry_after="Wed, 21 Oct 2099 07:28:00 GMT"))

    with pytest.raises(RateLimitError) as excinfo:
        BrowserFetcher(delay_s=0.0).get(URL)

    assert excinfo.value.retry_after is not None
    assert excinfo.value.retry_after >= 0
