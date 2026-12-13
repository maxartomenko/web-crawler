import httpx
import pytest

from crawler.robots import RobotsPolicy, load_robots
from tests.fakesite import FakeSite, raw, redirect

SITE = "https://example.com/"
ROBOTS = "https://example.com/robots.txt"
UA = "test-bot"


def test_parses_rules_and_crawl_delay() -> None:
    policy = RobotsPolicy.from_text("User-agent: *\nDisallow: /admin\nCrawl-delay: 2\n", UA)
    assert policy.allows("https://example.com/")
    assert not policy.allows("https://example.com/admin/users")
    assert policy.crawl_delay == 2.0


async def test_missing_robots_txt_allows_everything() -> None:
    policy = await load_robots(FakeSite({}).client(), SITE, UA)
    assert policy.allows("https://example.com/anything")


# RFC 9309 section 2.3.1.3: any 4xx means robots.txt is "unavailable" and the crawler
# may access everything, 401 and 403 included.
@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 429])
async def test_client_error_on_robots_txt_allows_everything(status: int) -> None:
    site = FakeSite({ROBOTS: raw(status, "text/plain")})
    policy = await load_robots(site.client(), SITE, UA)
    assert policy.allows("https://example.com/")


# RFC 9309 section 2.3.1.4: a 5xx or a network error means robots.txt is "unreachable" and
# the crawler must assume complete disallow.
@pytest.mark.parametrize("status", [500, 502, 503])
async def test_server_error_on_robots_txt_disallows_everything(status: int) -> None:
    site = FakeSite({ROBOTS: raw(status, "text/plain")})
    policy = await load_robots(site.client(), SITE, UA)
    assert not policy.allows("https://example.com/")


async def test_unreachable_robots_txt_disallows_everything() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    policy = await load_robots(FakeSite({ROBOTS: down}).client(), SITE, UA)
    assert not policy.allows("https://example.com/")


# RFC 9309 section 2.3.1.2: follow at least five consecutive redirects.
async def test_follows_redirects_to_robots_txt() -> None:
    moved = "https://www.example.com/robots.txt"
    site = FakeSite(
        {
            ROBOTS: redirect(moved),
            moved: raw(200, "text/plain", b"User-agent: *\nDisallow: /x\n"),
        }
    )
    policy = await load_robots(site.client(), SITE, UA)
    assert site.requests == [ROBOTS, moved]
    assert not policy.allows("https://example.com/x")
    assert policy.allows("https://example.com/y")


async def test_too_many_redirects_disallows_everything() -> None:
    loop = "https://example.com/loop.txt"
    site = FakeSite({ROBOTS: redirect(loop), loop: redirect(loop)})
    policy = await load_robots(site.client(), SITE, UA)
    assert not policy.allows("https://example.com/")


async def test_loads_rules_from_site() -> None:
    site = FakeSite({ROBOTS: raw(200, "text/plain", b"User-agent: test-bot\nDisallow: /x\n")})
    policy = await load_robots(site.client(), "https://example.com/deep/page", UA)
    assert site.requests == [ROBOTS]
    assert not policy.allows("https://example.com/x")
