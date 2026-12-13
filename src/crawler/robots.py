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


async def load_robots(client: httpx.AsyncClient, site_url: str, user_agent: str) -> RobotsPolicy:
    """Fetch and parse robots.txt, following the usual conventions for failures.

    4xx means there are no rules. 401/403 are treated as "keep out", matching the stdlib
    parser. A network error or 5xx is treated as "no rules" with a warning; arguably we
    should back off instead, but for a one-off crawl that felt too strict.
    """
    robots_url = urljoin(site_url, "/robots.txt")
    try:
        response = await client.get(robots_url)
    except httpx.HTTPError as exc:
        log.warning("couldn't fetch %s (%s), assuming no restrictions", robots_url, exc)
        return RobotsPolicy.from_text("", user_agent)

    if response.status_code in (401, 403):
        log.warning(
            "%s returned %d, treating the whole site as disallowed",
            robots_url,
            response.status_code,
        )
        return RobotsPolicy.from_text("User-agent: *\nDisallow: /", user_agent)
    if not response.is_success:
        if response.status_code >= 500:
            log.warning(
                "%s returned %d, assuming no restrictions", robots_url, response.status_code
            )
        return RobotsPolicy.from_text("", user_agent)
    return RobotsPolicy.from_text(response.text, user_agent)
