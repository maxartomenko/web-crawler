import asyncio

import httpx
import pytest

from crawler.crawler import Crawler, CrawlResult
from crawler.fetcher import Fetcher
from crawler.robots import RobotsPolicy
from tests.fakesite import FakeSite, Route, html, raw, redirect

ROOT = "https://example.com/"


async def crawl(
    site: FakeSite, start: str = ROOT, **kwargs: object
) -> tuple[dict[str, CrawlResult], Crawler]:
    results: dict[str, CrawlResult] = {}

    def collect(result: CrawlResult) -> None:
        assert result.url not in results, f"{result.url} reported twice"
        results[result.url] = result

    fetcher = Fetcher(site.client(), backoff=0, max_retries=0)
    crawler = Crawler(start, fetcher, **kwargs)  # type: ignore[arg-type]
    await asyncio.wait_for(crawler.run(collect), timeout=5)
    return results, crawler


async def test_visits_every_page_on_the_site_exactly_once() -> None:
    site = FakeSite(
        {
            ROOT: html('<a href="/a">a</a><a href="/b">b</a>'),
            "https://example.com/a": html('<a href="/">home</a><a href="/c">c</a>'),
            "https://example.com/b": html('<a href="/c">c</a><a href="/a#top">a</a>'),
            "https://example.com/c": html('<a href="/a">a</a>'),
        }
    )
    results, crawler = await crawl(site)

    assert set(results) == set(site.routes)
    assert sorted(site.requests) == sorted(site.routes)
    assert results["https://example.com/b"].links == (
        "https://example.com/c",
        "https://example.com/a",
    )
    assert crawler.stats.pages == 4
    assert crawler.stats.errors == 0


async def test_lists_but_does_not_follow_links_to_other_hosts() -> None:
    site = FakeSite(
        {
            ROOT: html("""
            <a href="https://facebook.com/monzo">fb</a>
            <a href="https://monzo.com/">parent domain</a>
            <a href="https://community.example.com/">sibling subdomain</a>
            <a href="http://example.com:8080/">other port</a>
            <a href="/local">local</a>
        """),
            "https://example.com/local": html("leaf"),
        }
    )
    results, _ = await crawl(site)

    assert site.requests == [ROOT, "https://example.com/local"]
    assert "https://facebook.com/monzo" in results[ROOT].links
    assert "https://community.example.com/" in results[ROOT].links


async def test_follows_redirects_within_the_site() -> None:
    site = FakeSite(
        {
            ROOT: html('<a href="/old">old</a>'),
            "https://example.com/old": redirect("/new"),
            "https://example.com/new": html("new"),
        }
    )
    results, _ = await crawl(site)

    assert results["https://example.com/old"].status == 301
    assert results["https://example.com/old"].links == ("https://example.com/new",)
    assert "https://example.com/new" in results


async def test_never_requests_off_site_redirect_targets() -> None:
    site = FakeSite(
        {
            ROOT: html('<a href="/out">out</a>'),
            "https://example.com/out": redirect("https://elsewhere.com/"),
        }
    )
    await crawl(site)
    assert "https://elsewhere.com/" not in site.requests


async def test_failed_pages_are_reported_and_the_crawl_carries_on() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("reset", request=request)

    site = FakeSite(
        {
            ROOT: html('<a href="/broken">x</a><a href="/missing">y</a><a href="/fine">z</a>'),
            "https://example.com/broken": boom,
            "https://example.com/fine": html("fine"),
        }
    )
    results, crawler = await crawl(site)

    assert results["https://example.com/broken"].error == "ConnectError: reset"
    assert results["https://example.com/missing"].status == 404
    assert results["https://example.com/fine"].status == 200
    assert crawler.stats.errors == 1
    assert crawler.stats.pages == 3


async def test_does_not_parse_non_html_resources() -> None:
    site = FakeSite(
        {
            ROOT: html('<a href="/doc.pdf">pdf</a>'),
            "https://example.com/doc.pdf": raw(200, "application/pdf", b'<a href="/hidden">'),
        }
    )
    results, _ = await crawl(site)
    assert results["https://example.com/doc.pdf"].links == ()
    assert "https://example.com/hidden" not in site.requests


async def test_stops_after_max_pages() -> None:
    links = "".join(f'<a href="/p{i}">{i}</a>' for i in range(20))
    routes = {ROOT: html(links)} | {f"https://example.com/p{i}": html("") for i in range(20)}
    site = FakeSite(routes)

    results, _ = await crawl(site, max_pages=5)
    assert len(results) == 5
    assert len(site.requests) == 5


def chain(length: int) -> dict[str, Route]:
    """ROOT -> /1 -> /2 -> ... -> /length, like an endless "next page" link."""
    routes: dict[str, Route] = {ROOT: html('<a href="/1">next</a>')}
    for i in range(1, length + 1):
        routes[f"https://example.com/{i}"] = html(f'<a href="/{i + 1}">next</a>')
    return routes


async def test_max_depth_zero_fetches_only_the_start_page_but_lists_its_links() -> None:
    site = FakeSite(chain(5))
    results, _ = await crawl(site, max_depth=0)
    assert site.requests == [ROOT]
    assert results[ROOT].links == ("https://example.com/1",)


async def test_max_depth_limits_how_many_links_away_from_the_start_we_go() -> None:
    site = FakeSite(chain(10))
    results, _ = await crawl(site, max_depth=2)
    assert site.requests == [ROOT, "https://example.com/1", "https://example.com/2"]
    # The deepest page we fetched still reports the link we chose not to follow.
    assert results["https://example.com/2"].links == ("https://example.com/3",)


async def test_max_depth_uses_the_shortest_path_to_a_page() -> None:
    # /deep is 3 hops away via /a/b, but only 1 hop away directly.
    site = FakeSite(
        {
            ROOT: html('<a href="/a">a</a><a href="/deep">deep</a>'),
            "https://example.com/a": html('<a href="/b">b</a>'),
            "https://example.com/b": html('<a href="/deep">deep</a>'),
            "https://example.com/deep": html('<a href="/deeper">deeper</a>'),
            "https://example.com/deeper": html(""),
        }
    )
    await crawl(site, max_depth=2, concurrency=1)
    assert "https://example.com/deeper" in site.requests
    assert "https://example.com/b" in site.requests


def test_link_seen_beyond_max_depth_can_still_be_scheduled_from_a_shallower_page() -> None:
    # With several workers, a deep page can finish before a shallow one that links to the
    # same URL. Seeing the URL too deep first must not stop us crawling it later.
    crawler = Crawler(ROOT, Fetcher(FakeSite({}).client()), max_depth=1)
    crawler._schedule("https://example.com/x", depth=2)
    assert crawler._queue.qsize() == 0
    crawler._schedule("https://example.com/x", depth=1)
    assert crawler._queue.qsize() == 1


def test_rejects_negative_max_depth() -> None:
    with pytest.raises(ValueError, match="max_depth"):
        Crawler(ROOT, Fetcher(FakeSite({}).client()), max_depth=-1)


async def test_concurrency_is_bounded_and_actually_used() -> None:
    links = "".join(f'<a href="/p{i}">{i}</a>' for i in range(30))
    routes = {ROOT: html(links)} | {f"https://example.com/p{i}": html("") for i in range(30)}
    site = FakeSite(routes, delay=0.01)

    results, _ = await crawl(site, concurrency=4)
    assert len(results) == 31
    assert site.max_in_flight == 4


async def test_respects_robots_txt() -> None:
    site = FakeSite(
        {
            ROOT: html('<a href="/public">p</a><a href="/private/secret">s</a>'),
            "https://example.com/public": html(""),
            "https://example.com/private/secret": html(""),
        }
    )
    robots = RobotsPolicy.from_text("User-agent: *\nDisallow: /private/", "test-bot")

    results, _ = await crawl(site, robots=robots)
    assert "https://example.com/private/secret" not in site.requests
    assert set(results) == {ROOT, "https://example.com/public"}


async def test_start_url_disallowed_by_robots_crawls_nothing() -> None:
    site = FakeSite({ROOT: html("")})
    robots = RobotsPolicy.from_text("User-agent: *\nDisallow: /", "test-bot")
    results, _ = await crawl(site, robots=robots)
    assert results == {}
    assert site.requests == []


async def test_error_in_result_handler_fails_the_crawl_instead_of_hanging() -> None:
    links = "".join(f'<a href="/p{i}">{i}</a>' for i in range(10))
    routes = {ROOT: html(links)} | {f"https://example.com/p{i}": html("") for i in range(10)}
    site = FakeSite(routes)

    def explode(result: CrawlResult) -> None:
        raise BrokenPipeError("stdout closed")

    crawler = Crawler(ROOT, Fetcher(site.client()), concurrency=1)
    with pytest.raises(BrokenPipeError):
        await asyncio.wait_for(crawler.run(explode), timeout=2)


@pytest.mark.parametrize("url", ["not a url", "ftp://example.com/", "/relative"])
def test_rejects_invalid_start_url(url: str) -> None:
    with pytest.raises(ValueError):
        Crawler(url, Fetcher(httpx.AsyncClient()))
