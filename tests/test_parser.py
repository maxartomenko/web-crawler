from crawler.parser import extract_links

PAGE = "https://example.com/blog/post"


def test_resolves_relative_links_against_page_url() -> None:
    html = """
        <a href="other">sibling</a>
        <a href="/about">root relative</a>
        <a href="../up">parent</a>
        <a href="//cdn.example.com/x">protocol relative</a>
        <a href="https://elsewhere.com/">absolute</a>
    """
    assert extract_links(html, PAGE) == [
        "https://example.com/blog/other",
        "https://example.com/about",
        "https://example.com/up",
        "https://cdn.example.com/x",
        "https://elsewhere.com/",
    ]


def test_drops_links_that_cannot_be_crawled() -> None:
    html = """
        <a href="mailto:hi@example.com">mail</a>
        <a href="javascript:void(0)">js</a>
        <a href="tel:123">phone</a>
        <a href="">empty</a>
        <a>no href</a>
        <a href="/ok">ok</a>
    """
    assert extract_links(html, PAGE) == ["https://example.com/ok"]


def test_deduplicates_preserving_first_occurrence_order() -> None:
    html = '<a href="/b"></a><a href="/a"></a><a href="/b#top"></a><a href="/a"></a>'
    assert extract_links(html, PAGE) == ["https://example.com/b", "https://example.com/a"]


def test_fragment_only_link_points_back_at_the_page() -> None:
    assert extract_links('<a href="#comments"></a>', PAGE) == [PAGE]


def test_honours_base_href() -> None:
    html = '<head><base href="/docs/"></head><body><a href="intro">intro</a></body>'
    assert extract_links(html, PAGE) == ["https://example.com/docs/intro"]


def test_only_anchor_tags_count_as_links() -> None:
    html = """
        <link rel="stylesheet" href="/style.css">
        <img src="/logo.png">
        <script src="/app.js"></script>
        <a href="/page">page</a>
    """
    assert extract_links(html, PAGE) == ["https://example.com/page"]


def test_decodes_html_entities_in_href() -> None:
    assert extract_links('<a href="/search?a=1&amp;b=2">', PAGE) == [
        "https://example.com/search?a=1&b=2"
    ]


def test_tolerates_malformed_html() -> None:
    html = '<div><a href="/one">one<p><a href="/two">two</div></span><a href=/three>'
    assert extract_links(html, PAGE) == [
        "https://example.com/one",
        "https://example.com/two",
        "https://example.com/three",
    ]
