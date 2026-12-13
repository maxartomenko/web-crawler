import httpx

from crawler.robots import RobotsPolicy, load_robots
from tests.fakesite import FakeSite, raw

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


async def test_forbidden_robots_txt_disallows_everything() -> None:
    site = FakeSite({ROBOTS: raw(403, "text/plain")})
    policy = await load_robots(site.client(), SITE, UA)
    assert not policy.allows("https://example.com/")


async def test_unreachable_robots_txt_allows_everything() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    policy = await load_robots(FakeSite({ROBOTS: down}).client(), SITE, UA)
    assert policy.allows("https://example.com/")


async def test_loads_rules_from_site() -> None:
    site = FakeSite({ROBOTS: raw(200, "text/plain", b"User-agent: test-bot\nDisallow: /x\n")})
    policy = await load_robots(site.client(), "https://example.com/deep/page", UA)
    assert site.requests == [ROBOTS]
    assert not policy.allows("https://example.com/x")
