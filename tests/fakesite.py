import asyncio
from collections.abc import Callable

import httpx

Route = Callable[[httpx.Request], httpx.Response]


def html(body: str, status: int = 200, charset: str = "utf-8") -> Route:
    content = f"<html><body>{body}</body></html>".encode(charset)
    headers = {"content-type": f"text/html; charset={charset}"}
    return lambda request: httpx.Response(status, headers=headers, content=content)


def redirect(location: str, status: int = 301) -> Route:
    return lambda request: httpx.Response(status, headers={"location": location})


def raw(status: int, content_type: str, body: bytes = b"") -> Route:
    return lambda request: httpx.Response(
        status, headers={"content-type": content_type}, content=body
    )


class FakeSite:
    """An in-memory website served through httpx.MockTransport.

    Records every request and the peak number of requests in flight, so tests can make
    assertions about deduplication and concurrency without touching the network.
    """

    def __init__(self, routes: dict[str, Route], delay: float = 0.0) -> None:
        self.routes = routes
        self.delay = delay
        self.requests: list[str] = []
        self.in_flight = 0
        self.max_in_flight = 0

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            route = self.routes.get(url)
            return route(request) if route else httpx.Response(404)
        finally:
            self.in_flight -= 1

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport)
