import pytest

from crawler.urls import normalise, site_of


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com", "https://example.com/"),
        ("HTTPS://Example.COM/Path", "https://example.com/Path"),
        ("https://example.com:443/a", "https://example.com/a"),
        ("http://example.com:80/a", "http://example.com/a"),
        ("http://example.com:8080/a", "http://example.com:8080/a"),
        ("https://example.com/a#section", "https://example.com/a"),
        ("https://example.com/a?b=1&a=2", "https://example.com/a?b=1&a=2"),
        ("https://example.com/a/", "https://example.com/a/"),
        ("  https://example.com/a \n", "https://example.com/a"),
        ("https://user:pw@example.com/a", "https://example.com/a"),
        ("http://[::1]:8080/a", "http://[::1]:8080/a"),
    ],
)
def test_normalise(url: str, expected: str) -> None:
    assert normalise(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "mailto:someone@example.com",
        "javascript:void(0)",
        "tel:+44123456",
        "ftp://example.com/file",
        "/relative/path",
        "https://",
        "http://example.com:notaport/",
        "",
    ],
)
def test_normalise_rejects_uncrawlable_urls(url: str) -> None:
    assert normalise(url) is None


def test_site_of_ignores_scheme_but_not_port() -> None:
    assert site_of("https://crawlme.monzo.com/about") == "crawlme.monzo.com"
    assert site_of("http://crawlme.monzo.com/") == "crawlme.monzo.com"
    assert site_of("http://crawlme.monzo.com:8080/") == "crawlme.monzo.com:8080"
