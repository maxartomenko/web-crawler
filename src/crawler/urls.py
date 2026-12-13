from urllib.parse import urldefrag, urlsplit, urlunsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalise(url: str) -> str | None:
    """Return a canonical form of an absolute URL, or None if it isn't something we can crawl.

    Two URLs that normalise to the same string are treated as the same page. We only do the
    safe, lossless normalisations here (case of scheme/host, default ports, empty path,
    fragments). Things like trailing slashes or query parameter order are left alone because
    servers are free to treat them as different resources.
    """
    url, _ = urldefrag(url.strip())
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None

    scheme = parts.scheme.lower()
    host = parts.hostname
    if scheme not in _DEFAULT_PORTS or not host:
        return None

    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    netloc = host if port in (None, _DEFAULT_PORTS[scheme]) else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def site_of(url: str) -> str:
    """The part of a normalised URL that decides whether two pages are on the same site.

    That's the host plus any non-default port. The scheme is ignored, so http:// and
    https:// links to the same host count as the same site.
    """
    return urlsplit(url).netloc
