import io
import json

from crawler.crawler import CrawlResult
from crawler.output import JsonLinesReporter, TextReporter


def render(result: CrawlResult) -> str:
    out = io.StringIO()
    TextReporter(out)(result)
    return out.getvalue()


def test_text_lists_page_then_indented_links() -> None:
    result = CrawlResult("https://example.com/", 200, ("https://example.com/a", "https://x.com/"))
    assert render(result) == (
        "https://example.com/\n    https://example.com/a\n    https://x.com/\n"
    )


def test_text_shows_non_200_status() -> None:
    assert (
        render(CrawlResult("https://example.com/gone", 404)) == "https://example.com/gone  [404]\n"
    )


def test_text_shows_errors() -> None:
    result = CrawlResult("https://example.com/", None, error="ReadTimeout")
    assert render(result) == "https://example.com/  [error: ReadTimeout]\n"


def test_jsonl_writes_one_object_per_line() -> None:
    out = io.StringIO()
    reporter = JsonLinesReporter(out)
    reporter(CrawlResult("https://example.com/", 200, ("https://example.com/a",)))
    reporter(CrawlResult("https://example.com/a", None, error="boom"))

    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines == [
        {
            "url": "https://example.com/",
            "status": 200,
            "links": ["https://example.com/a"],
            "error": None,
        },
        {"url": "https://example.com/a", "status": None, "links": [], "error": "boom"},
    ]
