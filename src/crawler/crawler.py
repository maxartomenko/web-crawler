import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from crawler.fetcher import Fetcher, FetchError
from crawler.parser import extract_links
from crawler.robots import RobotsPolicy
from crawler.urls import normalise, site_of

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CrawlResult:
    url: str
    status: int | None
    links: tuple[str, ...] = ()
    error: str | None = None


@dataclass
class CrawlStats:
    pages: int = 0
    errors: int = 0


ResultHandler = Callable[[CrawlResult], None]


class Crawler:
    """Crawls every reachable page on the start URL's site, using a fixed pool of workers.

    The crawl is a breadth-first-ish traversal driven by an asyncio.Queue. Workers pull a URL,
    fetch it, push any new in-scope links back onto the queue and hand the result to
    `on_result`. The crawl is finished when the queue is empty and every worker is idle,
    which is exactly what Queue.join() tells us.

    `max_depth` caps how many links away from the start URL we go (0 means just the start
    page). It's the defence against crawler traps such as endless "next page" pagination.
    Pages at the limit are still fetched and their links reported, just not followed.

    A Crawler instance is single-use: create a new one per crawl.
    """

    def __init__(
        self,
        start_url: str,
        fetcher: Fetcher,
        *,
        concurrency: int = 5,
        max_pages: int | None = None,
        max_depth: int | None = None,
        robots: RobotsPolicy | None = None,
    ) -> None:
        start = normalise(start_url)
        if start is None:
            raise ValueError(f"not an http(s) URL: {start_url!r}")
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if max_depth is not None and max_depth < 0:
            raise ValueError("max_depth must be 0 or more")

        self._start = start
        self._site = site_of(start)
        self._fetcher = fetcher
        self._concurrency = concurrency
        self._max_pages = max_pages
        self._max_depth = max_depth
        self._robots = robots

        self._queue: asyncio.Queue[tuple[str, int]] = asyncio.Queue()
        self._seen: set[str] = set()
        self._scheduled = 0
        self.stats = CrawlStats()

    async def run(self, on_result: ResultHandler) -> CrawlStats:
        self._schedule(self._start, depth=0)
        if self._scheduled == 0:
            log.warning("%s is disallowed by robots.txt, nothing to crawl", self._start)
            return self.stats

        workers = [
            asyncio.create_task(self._worker(on_result), name=f"crawl-worker-{i}")
            for i in range(self._concurrency)
        ]
        finished = asyncio.create_task(self._queue.join())
        try:
            # Workers only exit by raising (e.g. on_result blew up). Waiting on them as well
            # as the queue means a dead worker fails the crawl instead of hanging it.
            await asyncio.wait([finished, *workers], return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (finished, *workers):
                task.cancel()
            outcomes = await asyncio.gather(finished, *workers, return_exceptions=True)

        for outcome in outcomes:
            if isinstance(outcome, Exception):
                raise outcome
        return self.stats

    async def _worker(self, on_result: ResultHandler) -> None:
        while True:
            url, depth = await self._queue.get()
            try:
                result = await self._visit(url, depth)
                if result.error:
                    self.stats.errors += 1
                else:
                    self.stats.pages += 1
                on_result(result)
            finally:
                self._queue.task_done()

    async def _visit(self, url: str, depth: int) -> CrawlResult:
        try:
            page = await self._fetcher.fetch(url)
        except FetchError as exc:
            log.warning("failed to fetch %s: %s", url, exc)
            return CrawlResult(url, status=None, error=str(exc))
        except Exception as exc:
            # A bug or surprise on one page shouldn't take the whole crawl down with it.
            log.exception("unexpected error fetching %s", url)
            return CrawlResult(url, status=None, error=f"unexpected error: {exc!r}")

        if page.redirect_to:
            links: tuple[str, ...] = (page.redirect_to,)
        elif page.html is not None:
            links = tuple(extract_links(page.html, url))
        else:
            links = ()

        for link in links:
            self._schedule(link, depth + 1)
        return CrawlResult(url, status=page.status, links=links)

    def _schedule(self, url: str, depth: int) -> None:
        # This only ever runs on the event loop thread and never awaits, so checking and
        # updating _seen is atomic with respect to the other workers. No lock needed.
        if url in self._seen or site_of(url) != self._site:
            return
        if self._max_depth is not None and depth > self._max_depth:
            # Not added to _seen: a shallower page may still link here and bring it in range.
            return
        if self._max_pages is not None and self._scheduled >= self._max_pages:
            return
        self._seen.add(url)
        if self._robots and not self._robots.allows(url):
            log.debug("skipping %s, disallowed by robots.txt", url)
            return
        self._scheduled += 1
        self._queue.put_nowait((url, depth))
