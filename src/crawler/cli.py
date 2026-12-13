import argparse
import asyncio
import logging
import sys
import time
from typing import TextIO

import httpx

from crawler.crawler import Crawler, CrawlStats
from crawler.fetcher import Fetcher
from crawler.output import JsonLinesReporter, TextReporter
from crawler.ratelimit import RateLimiter
from crawler.robots import load_robots
from crawler.urls import normalise

log = logging.getLogger("crawler")

DEFAULT_USER_AGENT = "simple-crawler/0.1"


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return number


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crawl",
        description="Crawl every page on a single host, printing each page and the links on it.",
    )
    parser.add_argument("url", help="where to start, e.g. https://crawlme.monzo.com/")
    parser.add_argument(
        "-c",
        "--concurrency",
        type=_positive_int,
        default=5,
        help="number of pages fetched in parallel (default: 5)",
    )
    parser.add_argument(
        "--max-pages", type=_positive_int, help="stop after this many pages (default: no limit)"
    )
    parser.add_argument(
        "--max-depth",
        type=_non_negative_int,
        help="follow links at most this many hops from the start URL, 0 = only the start page "
        "(default: no limit)",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=10.0,
        help="per-request timeout in seconds (default: 10)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=2,
        help="retries for timeouts, connection errors and 429/5xx (default: 2)",
    )
    parser.add_argument(
        "--rate",
        type=_positive_float,
        help="max requests per second (default: robots.txt Crawl-delay, or none)",
    )
    parser.add_argument("--ignore-robots", action="store_true", help="don't read robots.txt")
    parser.add_argument("--format", choices=["text", "jsonl"], default="text")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="-v for progress, -vv for debug logging"
    )
    return parser


async def crawl(
    args: argparse.Namespace,
    out: TextIO,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CrawlStats:
    reporter = JsonLinesReporter(out) if args.format == "jsonl" else TextReporter(out)
    client = httpx.AsyncClient(
        transport=transport,
        timeout=args.timeout,
        headers={"User-Agent": args.user_agent},
        limits=httpx.Limits(max_connections=args.concurrency),
    )
    async with client:
        robots = None
        if not args.ignore_robots:
            robots = await load_robots(client, args.url, args.user_agent)

        rate = args.rate
        if rate is None and robots and robots.crawl_delay:
            rate = 1 / robots.crawl_delay
            log.info("using robots.txt Crawl-delay of %ss", robots.crawl_delay)

        fetcher = Fetcher(
            client,
            max_retries=args.retries,
            rate_limiter=RateLimiter(rate) if rate else None,
        )
        crawler = Crawler(
            args.url,
            fetcher,
            concurrency=args.concurrency,
            max_pages=args.max_pages,
            max_depth=args.max_depth,
            robots=robots,
        )
        return await crawler.run(reporter)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if normalise(args.url) is None:
        parser.error(f"not an http(s) URL: {args.url}")

    level = {0: logging.WARNING, 1: logging.INFO}.get(args.verbose, logging.DEBUG)
    logging.basicConfig(level=level, stream=sys.stderr, format="%(levelname)s %(message)s")
    if args.verbose < 2:
        logging.getLogger("httpx").setLevel(logging.WARNING)

    started = time.monotonic()
    try:
        stats = asyncio.run(crawl(args, sys.stdout))
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130

    elapsed = time.monotonic() - started
    print(f"crawled {stats.pages} pages in {elapsed:.1f}s, {stats.errors} failed", file=sys.stderr)
    return 0
