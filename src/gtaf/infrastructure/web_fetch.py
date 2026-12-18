"""HTTP fetching for web sources (SPEC-018, SPEC-020).

Two measured facts shape this module:

1. **The client identifies itself honestly.** SPEC-020 FR-11 overrides SPEC-018's browser headers: the request
   carries a User-Agent that names the project and a contact, never a browser string.
2. **robots.txt is a preference we honour, not a puzzle to solve.** The parser implements the parts that matter
   (`Allow`, `Disallow`, `*` wildcards, longest-match, case-sensitive paths) and answers conservatively when a
   rule is ambiguous.

The fetcher also rate-limits per origin, so a nightly run does not become a burst.
"""

from __future__ import annotations

import email.utils
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlparse

from gtaf.domain.web import (
    FAILURE_RATE_LIMIT,
    FAILURE_SERVER_ERROR,
    FAILURE_TIMEOUT,
    FAILURE_TRANSPORT,
    FAILURE_UNREACHABLE,
    RATE_LIMIT_HTTP,
    HttpBlockedError,
    RateLimitError,
    RequestTimeoutError,
    RobotsRead,
    SiteDownError,
)
from gtaf.domain.web import (
    WebFetchError as FetchError,
)

# SPEC-020 FR-11: an honest User-Agent naming the project and a contact — never a browser string. SPEC-018 sent
# browser headers because one site refused a bare client; the approved SPEC-020 overrides that. The Accept headers
# are not an identity claim, they describe the response formats the client understands.
PROJECT_USER_AGENT = (
    "GTAF-web-monitor/1.0 (+https://github.com/ggotua/Propaganda-Monitoring-Dashboard)"
)
REQUEST_HEADERS = {
    "User-Agent": PROJECT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ka-GE,ka;q=0.9,en;q=0.8",
}

DEFAULT_DELAY_S = 1.0
TIMEOUT_S = 30


@dataclass(frozen=True, slots=True)
class RobotsPolicy:
    """A parsed subset of robots.txt for one origin.

    Attributes:
        rules: ``(allow, path_pattern)`` pairs; ``allow`` is True for ``Allow:``.
        crawl_delay: Declared delay in seconds, when present.
    """

    rules: tuple[tuple[bool, str], ...] = ()
    crawl_delay: float | None = None

    def allows(self, path: str) -> bool:
        """Decide whether a path may be fetched.

        Args:
            path: URL path, including the query string.

        Returns:
            True when no rule matches or the longest matching rule is an ``Allow``.

        Notes:
            Longest match wins, and a ``Disallow`` beats an ``Allow`` of the same length — the conservative
            reading. Paths are compared case-sensitively, because `robots.txt` matching is case-sensitive and
            treating `/News/` as `/news/` would both over- and under-block depending on the site.
        """
        best_length = -1
        best_allow = True
        for allow, pattern in self.rules:
            if not _matches(pattern, path):
                continue
            length = len(pattern)
            if length > best_length or (length == best_length and not allow):
                best_length = length
                best_allow = allow
        return best_allow


def _matches(pattern: str, path: str) -> bool:
    """Return True when a robots pattern matches a path.

    Args:
        pattern: Rule text, possibly containing ``*`` or ``%``.
        path: URL path.

    Returns:
        True on a match.

    Notes:
        RFC 9309 names ``*`` as the wildcard and ``$`` as end-of-string. Formula's ``/news/%`` uses ``%`` where
        RFC 9309 would use ``*`` — read as a wildcard it blocks lowercase ``/news/…`` while leaving the
        capital-``N`` ``/News/<id>`` article pages allowed, which is exactly George's decision (D-048). Both
        ``*`` and ``%`` are therefore treated as wildcards; paths stay case-sensitive.
    """
    import re

    if not pattern:
        return False
    if "*" not in pattern and "%" not in pattern:
        return path.startswith(pattern)
    regex = "^" + ".*".join(_escape(part) for part in re.split(r"[*%]", pattern))
    return _search(regex, path)


def _escape(text: str) -> str:
    """Escape a literal fragment for a regular expression."""
    import re

    return re.escape(text)


def _search(pattern: str, text: str) -> bool:
    """Search a compiled pattern against text."""
    import re

    return re.search(pattern, text) is not None


def parse_robots(text: str, *, user_agent: str = "*") -> RobotsPolicy:
    """Parse the group that applies to our user agent.

    Args:
        text: robots.txt body.
        user_agent: Agent token to match; the project sends a browser string, so ``*`` is the group that
            applies unless a site names it.

    Returns:
        The policy for that agent, or an empty policy when no group matches.

    Notes:
        Only the matching group is used, per RFC 9309. Groups listing several agents are supported.
    """
    rules: list[tuple[bool, str]] = []
    crawl_delay: float | None = None
    in_group = False
    matched_group = False

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field_name, _, value = line.partition(":")
        field_name = field_name.strip().lower()
        value = value.strip()

        if field_name == "user-agent":
            if matched_group and value.lower() not in {user_agent.lower(), "*"}:
                # A new group starts only after the previous one has been consumed.
                in_group = False
            else:
                in_group = value.lower() in {user_agent.lower(), "*"}
                matched_group = matched_group or in_group
            continue

        if not in_group:
            continue
        if field_name == "disallow":
            rules.append((False, value))
        elif field_name == "allow":
            rules.append((True, value))
        elif field_name == "crawl-delay":
            try:
                crawl_delay = float(value)
            except ValueError:
                crawl_delay = None

    return RobotsPolicy(rules=tuple(rules), crawl_delay=crawl_delay)


@dataclass
class BrowserFetcher:
    """Fetch pages as a browser would, politely.

    Attributes:
        delay_s: Minimum seconds between two requests to the same origin.
        _last_request: Monotonic time of the last request per origin.
        _robots: Cached policies per origin.
    """

    delay_s: float = DEFAULT_DELAY_S
    _last_request: dict[str, float] = field(default_factory=dict)
    _robots: dict[str, RobotsPolicy] = field(default_factory=dict)
    _robots_reads: dict[str, RobotsRead] = field(default_factory=dict)
    _clock: Callable[[], float] = time.monotonic
    _sleep: Callable[[float], None] = time.sleep

    def _throttle(self, origin: str) -> None:
        """Sleep so two requests to one origin are at least ``delay_s`` apart."""
        previous = self._last_request.get(origin)
        now = self._clock()
        if previous is not None:
            wait = self.delay_s - (now - previous)
            if wait > 0:
                self._sleep(wait)
        self._last_request[origin] = self._clock()

    def get(self, url: str, *, timeout: int = TIMEOUT_S) -> str:
        """Fetch a URL with an honest, project-named header set.

        Args:
            url: Absolute URL.
            timeout: Request timeout in seconds.

        Returns:
            Response body as text.

        Raises:
            RateLimitError: On HTTP 429/503 — the origin asked us to slow down; carries ``Retry-After`` when
                the response named one (D-052).
            HttpBlockedError: On HTTP 403 — a permission block, reported as itself rather than hidden as a
                generic failure.
            RequestTimeoutError: When the request exceeds ``timeout``.
            SiteDownError: When the host cannot be reached at the transport level.
            FetchError: On any other HTTP or transport failure, with the reason preserved.
        """
        origin = _origin(url)
        self._throttle(origin)
        request = urllib.request.Request(url, headers=REQUEST_HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return str(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code in RATE_LIMIT_HTTP:
                raise RateLimitError(
                    f"HTTP {exc.code} for {url}",
                    status=exc.code,
                    retry_after=_parse_retry_after(exc),
                ) from exc
            if exc.code == 403:
                raise HttpBlockedError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
            raise FetchError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
        except TimeoutError as exc:
            raise RequestTimeoutError(f"timeout for {url}") from exc
        except urllib.error.URLError as exc:
            raise SiteDownError(f"unreachable for {url}") from exc
        except Exception as exc:
            raise FetchError(f"{type(exc).__name__} for {url}") from exc

    def robots_read(self, url: str) -> RobotsRead:
        """Read robots.txt for a URL's origin and report *which* of four things happened (SPEC-024 A1).

        Args:
            url: Any URL on the origin.

        Returns:
            The typed read: a body, or a 4xx status (no rules), or a failure class with its status.

        Notes:
            Only an answer is cached per origin; a failed read is **not**, so a transient failure does not
            answer every later question in the same process with a stale "unreadable" (FR-A1.1). The one
            retry FR-A1.2 allows belongs to the gate, not here, so this method makes exactly one attempt.
        """
        origin = _origin(url)
        cached = self._robots_reads.get(origin)
        if cached is not None:
            return cached
        read = self._read_robots(origin)
        if read.failure is None:
            self._robots_reads[origin] = read
        return read

    def _read_robots(self, origin: str) -> RobotsRead:
        """Read one origin's robots.txt, turning each typed failure into a :class:`RobotsRead`.

        Args:
            origin: ``scheme://host``.

        Returns:
            The typed read. A 403 is an answer (4xx: no restrictions under RFC 9309); a 429/503, a 5xx, a
            timeout and an unreachable host are failures, each with its own class.
        """
        try:
            text = self.get(f"{origin}/robots.txt")
        except RateLimitError as exc:
            return RobotsRead(
                status=exc.status, failure=FAILURE_RATE_LIMIT, retry_after=exc.retry_after
            )
        except HttpBlockedError as exc:
            # 403: a 4xx, so RFC 9309 reads it as "no rules" - the gate records and, when a file was held,
            # alerts; it is never a change (FR-A1.6).
            return RobotsRead(status=exc.status or 403)
        except RequestTimeoutError:
            return RobotsRead(failure=FAILURE_TIMEOUT)
        except SiteDownError:
            return RobotsRead(failure=FAILURE_UNREACHABLE)
        except FetchError as exc:
            status = exc.status
            if status is not None and 400 <= status < 500:
                return RobotsRead(status=status)
            if status is None:
                return RobotsRead(failure=FAILURE_TRANSPORT)
            return RobotsRead(status=status, failure=FAILURE_SERVER_ERROR)
        return RobotsRead(body=text, status=200)

    def robots_text(self, url: str) -> str | None:
        """Return the raw robots.txt body for a URL's origin, or None when there is no body.

        Args:
            url: Any URL on the origin.

        Returns:
            The file body, or None when it is missing (4xx) or unreadable (RFC 9309: allow-all).

        Notes:
            Kept for ``allowed()`` and for callers that only need the policy. The change detector must not
            use it: it cannot tell an absent file from an unreadable one (FR-A1.1).
        """
        return self.robots_read(url).body

    def robots(self, url: str) -> RobotsPolicy:
        """Return the robots policy for a URL's origin.

        Args:
            url: Any URL on the origin.

        Returns:
            The policy; an empty (allow-all) policy when robots.txt is missing or unreadable.

        Notes:
            RFC 9309 permits treating an absent robots.txt as allow-all, and a site that hides the file from
            us cannot be assumed to forbid everything.
        """
        origin = _origin(url)
        if origin in self._robots:
            return self._robots[origin]
        text = self.robots_text(url)
        policy = parse_robots(text) if text is not None else RobotsPolicy()
        self._robots[origin] = policy
        return policy

    def allowed(self, url: str) -> bool:
        """Decide whether robots.txt permits fetching this URL.

        Args:
            url: Absolute URL.

        Returns:
            True when allowed.
        """
        return self.robots(url).allows(_path(url))


def _parse_retry_after(exc: urllib.error.HTTPError) -> int | None:
    """Return the seconds a rate-block response named in ``Retry-After``, or None.

    Args:
        exc: The ``HTTPError`` a 429/503 raised.

    Returns:
        Whole seconds to wait, or None when the response carried no header or an unparseable one.

    Notes:
        RFC 9110 allows either delta-seconds (``120``) or an HTTP-date. A delta is read directly; a date is
        measured against the wall clock. A value we cannot read is None rather than a guess — the caller rests
        the outlet for its own floor anyway (D-052).
    """
    raw = exc.headers.get("Retry-After")
    if raw is None:
        return None
    raw = raw.strip()
    if raw.isdigit():
        return int(raw)
    try:
        when = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    delta = int((when - datetime.now(UTC)).total_seconds())
    return max(0, delta)


def _origin(url: str) -> str:
    """Return ``scheme://host`` for a URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _path(url: str) -> str:
    """Return the path plus query for a URL."""
    parsed = urlparse(url)
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")
