import io

import pytest

from crawler.cli import build_parser, crawl, main
from tests.fakesite import FakeSite, html, raw


async def test_end_to_end_crawl_prints_pages_and_respects_robots() -> None:
    site = FakeSite(
        {
            "https://example.com/robots.txt": raw(
                200, "text/plain", b"User-agent: *\nDisallow: /no\n"
            ),
            "https://example.com/": html('<a href="/yes">y</a><a href="/no">n</a>'),
            "https://example.com/yes": html('<a href="https://facebook.com/">fb</a>'),
        }
    )
    args = build_parser().parse_args(["https://example.com/"])
    out = io.StringIO()

    stats = await crawl(args, out, transport=site.transport)

    assert stats.pages == 2
    assert "https://example.com/no" not in site.requests
    assert out.getvalue().splitlines() == [
        "https://example.com/",
        "    https://example.com/yes",
        "    https://example.com/no",
        "https://example.com/yes",
        "    https://facebook.com/",
    ]


async def test_ignore_robots_skips_fetching_it() -> None:
    site = FakeSite({"https://example.com/": html("")})
    args = build_parser().parse_args(["--ignore-robots", "https://example.com/"])
    await crawl(args, io.StringIO(), transport=site.transport)
    assert site.requests == ["https://example.com/"]


@pytest.mark.parametrize(
    "argv",
    [
        ["ftp://example.com/"],
        ["--concurrency", "0", "https://example.com/"],
        ["--timeout", "-1", "https://example.com/"],
        ["--max-depth", "-1", "https://example.com/"],
    ],
)
def test_rejects_bad_arguments(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2


async def test_max_depth_option_limits_the_crawl() -> None:
    site = FakeSite(
        {
            "https://example.com/": html('<a href="/1">1</a>'),
            "https://example.com/1": html('<a href="/2">2</a>'),
            "https://example.com/2": html(""),
        }
    )
    args = build_parser().parse_args(
        ["--ignore-robots", "--max-depth", "1", "https://example.com/"]
    )
    stats = await crawl(args, io.StringIO(), transport=site.transport)
    assert stats.pages == 2
    assert site.requests == ["https://example.com/", "https://example.com/1"]
