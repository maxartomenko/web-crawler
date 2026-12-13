import asyncio
import logging
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from crawler.ratelimit import RateLimiter
from crawler.urls import normalise

log = logging.getLogger(__name__)

HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class Page:
    status: int
    html: str | None = None
    redirect_to: str | None = None


class FetchError(Exception):
    """The page couldn't be fetched at all (as opposed to fetched with an error status)."""


class Fetcher:
    """Fetches a single URL, with retries, a body size cap and optional rate limiting.

    Redirects are deliberately not followed here. A redirect is returned as a Page with
    `redirect_to` set, and the crawler decides whether the target is in scope. That way we
    never send a request to another host, and redirect targets go through the same
    deduplication as every other link.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        max_retries: int = 2,
        backoff: float = 0.5,
        max_bytes: int = 5 * 1024 * 1024,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        self._client = client
        self._max_retries = max_retries
        self._backoff = backoff
        self._max_bytes = max_bytes
        self._rate_limiter = rate_limiter

    async def fetch(self, url: str) -> Page:
        attempt = 0
        while True:
            if self._rate_limiter:
                await self._rate_limiter.wait()
            try:
                page = await self._fetch_once(url)
            except httpx.TransportError as exc:  # connection errors and timeouts
                if attempt >= self._max_retries:
                    raise FetchError(_describe(exc)) from exc
                log.debug("%s failed with %s", url, _describe(exc))
            else:
                if page.status not in RETRYABLE_STATUSES or attempt >= self._max_retries:
                    return page
                log.debug("%s returned %d", url, page.status)

            attempt += 1
            delay = self._backoff * 2 ** (attempt - 1)
            log.info("retrying %s in %.1fs (attempt %d)", url, delay, attempt + 1)
            await asyncio.sleep(delay)

    async def _fetch_once(self, url: str) -> Page:
        async with self._client.stream("GET", url) as response:
            status = response.status_code
            if response.is_redirect:
                location = response.headers.get("location", "")
                return Page(status, redirect_to=normalise(urljoin(url, location)))
            if not response.is_success or not _is_html(response):
                return Page(status)

            body = await self._read_capped(response)
            return Page(status, html=body.decode(response.encoding or "utf-8", errors="replace"))

    async def _read_capped(self, response: httpx.Response) -> bytes:
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > self._max_bytes:
                raise FetchError(f"response larger than {self._max_bytes} bytes")
            chunks.append(chunk)
        return b"".join(chunks)


def _is_html(response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "")
    return content_type.split(";")[0].strip().lower() in HTML_CONTENT_TYPES


def _describe(exc: Exception) -> str:
    detail = str(exc)
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
