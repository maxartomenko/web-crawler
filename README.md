# crawler

A small concurrent web crawler. Give it a URL and it visits every page it can reach on that
site, printing each page and the links found on it. Links to other hosts (including other
subdomains) are printed but not followed.

## Running

Needs Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run crawl https://crawlme.monzo.com/
```

Useful options:

```
-c, --concurrency N   pages fetched in parallel (default 5)
--max-pages N         stop after N pages
--max-depth N         follow links at most N hops from the start URL (0 = start page only)
--rate R              at most R requests/second (defaults to robots.txt Crawl-delay if set)
--timeout S           per-request timeout (default 10s)
--retries N           retries for timeouts, connection errors, 429 and 5xx (default 2)
--format jsonl        one JSON object per page instead of the text format
--ignore-robots       don't fetch robots.txt
-v / -vv              progress / debug logging on stderr
```

Results go to stdout and logs to stderr, so `crawl URL > out.txt` gives you clean output.

Output looks like this. Non-200 responses and failures are flagged next to the URL:

```
https://crawlme.monzo.com/
    https://crawlme.monzo.com/about.html
    https://facebook.com/monzo
https://crawlme.monzo.com/old-page  [301]
    https://crawlme.monzo.com/new-page
https://crawlme.monzo.com/missing  [404]
https://crawlme.monzo.com/slow  [error: ReadTimeout]
```

## Tests

```sh
uv run pytest --cov=crawler
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

GitHub Actions runs the same checks on every pull request and push to `main`, with the tests
on Python 3.11 to 3.14.

None of the tests touch the network. `tests/fakesite.py` serves an in-memory site through
`httpx.MockTransport`. It also records requests and peak concurrency, so the tests can check
things like "every page is fetched exactly once" and "never more than N requests in flight".

## Design

```
cli.py        argument parsing, wiring, output selection
crawler.py    the crawl loop: queue, workers, scope and dedup
fetcher.py    one HTTP GET: retries, redirects, content-type and size checks
parser.py     HTML -> list of absolute links
urls.py       URL normalisation and "same site" check
robots.py     robots.txt loading
ratelimit.py  global requests/second limit
output.py     text and JSON lines reporters
```

The pieces only depend "downwards". The crawler doesn't know about argparse or stdout: it
takes a `Fetcher` and a callback for results. The fetcher doesn't know about HTML. The
parser doesn't know about HTTP. That's mostly what makes them easy to test on their own.

### Concurrency

I used asyncio rather than threads. A crawler spends nearly all its time waiting on the
network, which is what asyncio is good at, and httpx gives a decent async client with
connection pooling.

The crawl is a fixed pool of N worker tasks pulling from an `asyncio.Queue`. Each worker
fetches a URL, schedules any new in-scope links and reports the result. `Queue.join()`
tells us when we're done: the queue is empty *and* no worker is still processing an item,
so no more links can turn up. A fixed pool also means N is a hard cap on in-flight
requests, which matters for not hammering the site.

The `seen` set has no lock. Everything runs on one event loop thread, and `_schedule()`
never awaits between checking the set and adding to it, so another worker can't run in
between. If this moved to threads, or the check became async (e.g. a shared Redis set),
that would need revisiting.

If a worker dies (in practice only when the result callback raises, e.g. stdout is a closed
pipe), the crawl fails instead of hanging on `join()` forever. `run()` waits on the workers
as well as the queue.

### Behaviour worth knowing about

- **Scope** is the start URL's host and port. `http://` and `https://` on the same host
  count as the same site. `community.monzo.com` does not count as `crawlme.monzo.com`.
- **Deduplication** works on normalised URLs: lowercase scheme and host, default port
  removed, fragment dropped, empty path turned into `/`. I deliberately don't strip
  trailing slashes or reorder query strings, because servers can treat those as different
  pages.
- **Redirects aren't followed automatically.** A 3xx is reported as a page whose only
  link is the `Location`, and that link goes through the normal scope and dedup checks.
  This means we never send a request to another host just because something redirected
  there, and `/a` -> `/b` doesn't fetch `/b` twice if it's also linked directly.
- **Only `<a href>` counts as a link.** `<base href>` is honoured. Stylesheets, scripts
  and images are ignored, and so are `mailto:`, `javascript:` and similar.
- **Non-HTML responses** (PDFs, images...) are reported but the body isn't downloaded or
  parsed. Responses bigger than 5 MB are treated as errors.
- **Retries** use exponential backoff for timeouts, connection errors, 429 and 5xx. Other
  4xx responses are reported straight away.
- **robots.txt** is respected by default, including `Crawl-delay`. Failures follow
  RFC 9309: redirects are followed, any 4xx (401/403 included) means no restrictions, and a
  5xx or network error means stay out entirely. Python's `robotparser` treats 401/403 as
  "stay out", which predates the RFC, so the loader handles status codes itself.
- **Crawler traps.** `crawlme.monzo.com` has `/blog/N.html` and `/products/N.html`
  pagination that never seems to end: an unbounded crawl passed 39,000 pages and page 920
  without hitting the last one. `--max-depth` caps how many hops from the start URL we go.
  Pages at the limit are still fetched and their links printed, but not followed. A link
  first seen too deep isn't marked as seen, so a shallower page can still bring it in range.
  With several workers, depth is "hops along the path we found first", which can be longer
  than the shortest path when a deep page finishes before a shallow one. That's close
  enough for a safety limit; exact BFS depth would need level-by-level crawling.
- One bad page never stops the crawl. It's reported with an error and the rest carries on.

## Trade-offs and what I'd do next

- **Everything is in memory.** The frontier and the seen set grow with the site. That's
  fine for one site, but a really large crawl would want a persistent frontier (and a way to
  resume), or at least a bloom filter for `seen`.
- **Output order isn't deterministic.** Pages are printed as they finish, which depends on
  timing. Sorting would mean holding everything until the end, and streaming felt more
  useful. `--format jsonl` makes it easy to post-process.
- **One process, one site.** To scale out I'd split it into a shared queue (e.g. per-host
  partitions) with stateless fetch workers. The `Fetcher`/`Crawler` split is roughly where
  that boundary would sit.
- **No JavaScript rendering.** Links that only exist after client-side JS runs won't be
  found. A headless browser would fix that, at a big cost in speed and complexity.
- **Same page on http and https** is crawled twice if both are linked. I left scheme as
  part of the page's identity because I couldn't assume a server returns the same content
  for both.
- **GETs for non-HTML links.** We still send a request for `/file.pdf` to find out it's a
  PDF, though we stop before reading the body. A HEAD first, or skipping by extension, would
  save requests but adds round trips or guesswork.
- I didn't add `rel="nofollow"` handling, `<meta name="robots">`, sitemap.xml discovery or
  `<meta charset>` sniffing (it uses the HTTP header charset, falling back to UTF-8).
- A per-host rate limiter would matter if this crawled several hosts. With one host, the
  global `--rate` plus the concurrency cap is enough.
