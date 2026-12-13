import json
from dataclasses import asdict
from typing import TextIO

from crawler.crawler import CrawlResult


class TextReporter:
    """Prints each page followed by its links, indented. One write per page so output from
    concurrent workers never interleaves."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def __call__(self, result: CrawlResult) -> None:
        header = result.url
        if result.error:
            header += f"  [error: {result.error}]"
        elif result.status != 200:
            header += f"  [{result.status}]"
        lines = [header, *(f"    {link}" for link in result.links)]
        self._stream.write("\n".join(lines) + "\n")
        self._stream.flush()


class JsonLinesReporter:
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def __call__(self, result: CrawlResult) -> None:
        self._stream.write(json.dumps(asdict(result)) + "\n")
        self._stream.flush()
