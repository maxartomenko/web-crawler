import logging
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger(__name__)


class RobotsPolicy:
    def __init__(self, parser: RobotFileParser, user_agent: str) -> None:
        self._parser = parser
        self._user_agent = user_agent

    def allows(self, url: str) -> bool:
        return self._parser.can_fetch(self._user_agent, url)

    @property
    def crawl_delay(self) -> float | None:
        delay = self._parser.crawl_delay(self._user_agent)
        return float(delay) if delay is not None else None

    @classmethod
    def from_text(cls, text: str, user_agent: str) -> "RobotsPolicy":
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        return cls(parser, user_agent)


DISALLOW_ALL = "User-agent: *\nDisallow: /"


async def load_robots(client: httpx.AsyncClient, site_url: str, user_agent: str) -> RobotsPolicy:
    """Fetch and parse robots.txt, handling failures as RFC 9309 section 2.3.1 says.

    - Redirects are followed (the RFC asks for at least five hops).
    - Any 4xx, 401 and 403 included, means the file is "unavailable": no restrictions.
      Python's robotparser treats 401/403 as "keep out", which predates the RFC.
    - A 5xx or a network error means the file is "unreachable": assume complete disallow,
      because the server may be telling us to back off.
    """
    robots_url = urljoin(site_url, "/robots.txt")
    try:
        response = await client.get(robots_url, follow_redirects=True)
    except httpx.HTTPError as exc:
        log.warning(
            "couldn't fetch %s (%s), treating the whole site as disallowed", robots_url, exc
        )
        return RobotsPolicy.from_text(DISALLOW_ALL, user_agent)

    status = response.status_code
    if status >= 500:
        log.warning("%s returned %d, treating the whole site as disallowed", robots_url, status)
        return RobotsPolicy.from_text(DISALLOW_ALL, user_agent)
    if not response.is_success:
        log.info("%s returned %d, assuming no restrictions", robots_url, status)
        return RobotsPolicy.from_text("", user_agent)
    return RobotsPolicy.from_text(response.text, user_agent)
