import httpx
import pytest

from crawler.fetcher import Fetcher, FetchError
from tests.fakesite import FakeSite, html, raw, redirect

URL = "https://example.com/page"


def make_fetcher(site: FakeSite, **kwargs: object) -> Fetcher:
    kwargs.setdefault("backoff", 0)
    return Fetcher(site.client(), **kwargs)  # type: ignore[arg-type]


async def test_returns_html_body() -> None:
    site = FakeSite({URL: html('<a href="/x">x</a>')})
    page = await make_fetcher(site).fetch(URL)
    assert page.status == 200
    assert page.html is not None and '<a href="/x">' in page.html


async def test_decodes_using_declared_charset() -> None:
    site = FakeSite({URL: html("café", charset="latin-1")})
    page = await make_fetcher(site).fetch(URL)
    assert page.html is not None and "café" in page.html


@pytest.mark.parametrize("content_type", ["application/pdf", "image/png", "text/plain", ""])
async def test_non_html_responses_have_no_body(content_type: str) -> None:
    site = FakeSite({URL: raw(200, content_type, b"<a href='/x'>")})
    page = await make_fetcher(site).fetch(URL)
    assert page.status == 200
    assert page.html is None


async def test_accepts_xhtml() -> None:
    site = FakeSite({URL: raw(200, "application/xhtml+xml", b"<a href='/x'>x</a>")})
    page = await make_fetcher(site).fetch(URL)
    assert page.html is not None


async def test_reports_redirect_without_following_it() -> None:
    site = FakeSite({URL: redirect("/new#frag"), "https://example.com/new": html("new")})
    page = await make_fetcher(site).fetch(URL)
    assert page.status == 301
    assert page.redirect_to == "https://example.com/new"
    assert site.requests == [URL]


async def test_error_status_is_returned_not_raised_and_not_retried() -> None:
    site = FakeSite({URL: html("gone", status=404)})
    page = await make_fetcher(site).fetch(URL)
    assert page.status == 404
    assert page.html is None
    assert len(site.requests) == 1


async def test_retries_server_errors_until_success() -> None:
    responses = iter([httpx.Response(503), httpx.Response(502)])

    def flaky(request: httpx.Request) -> httpx.Response:
        return next(responses, None) or html("finally")(request)

    site = FakeSite({URL: flaky})
    page = await make_fetcher(site, max_retries=2).fetch(URL)
    assert page.status == 200
    assert len(site.requests) == 3


async def test_gives_up_after_max_retries_and_returns_last_response() -> None:
    site = FakeSite({URL: lambda request: httpx.Response(503)})
    page = await make_fetcher(site, max_retries=2).fetch(URL)
    assert page.status == 503
    assert len(site.requests) == 3


async def test_transport_errors_are_retried_then_raised() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    site = FakeSite({URL: broken})
    with pytest.raises(FetchError, match="ConnectError: connection refused"):
        await make_fetcher(site, max_retries=1).fetch(URL)
    assert len(site.requests) == 2


async def test_timeout_raises_fetch_error() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("", request=request)

    site = FakeSite({URL: slow})
    with pytest.raises(FetchError, match="^ReadTimeout$"):
        await make_fetcher(site, max_retries=0).fetch(URL)


async def test_refuses_bodies_over_the_size_limit() -> None:
    site = FakeSite({URL: raw(200, "text/html", b"x" * 2048)})
    with pytest.raises(FetchError, match="larger than 1024 bytes"):
        await make_fetcher(site, max_bytes=1024).fetch(URL)
