from html.parser import HTMLParser
from urllib.parse import urljoin

from crawler.urls import normalise


class _LinkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base_href: str | None = None
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)
        elif tag == "base" and self.base_href is None:
            self.base_href = dict(attrs).get("href")


def extract_links(html: str, page_url: str) -> list[str]:
    """Return the absolute, normalised links from <a href> tags, in document order, deduplicated.

    Links that can't be crawled (mailto:, javascript:, tel:, malformed URLs...) are dropped.
    Off-site links are kept: deciding what to follow is the crawler's job, not the parser's.
    """
    collector = _LinkCollector()
    collector.feed(html)
    collector.close()

    base = urljoin(page_url, collector.base_href) if collector.base_href else page_url
    links: dict[str, None] = {}
    for href in collector.hrefs:
        url = normalise(urljoin(base, href))
        if url is not None:
            links.setdefault(url)
    return list(links)
