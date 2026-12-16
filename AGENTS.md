# AGENTS.md

Instructions for AI coding agents working in this repository. `README.md` explains the design
and its trade-offs: read it before changing behaviour, and keep it in step with the code.

## Commands

```sh
uv sync                            # install, including dev tools
uv run pytest                      # all tests, well under a second, no network
uv run pytest tests/test_robots.py # one file
uv run ruff check .                # lint
uv run ruff format .               # format
uv run mypy                        # strict type check of src/
```

Tests, lint, format and mypy must all pass before a change is finished.

When running against a real site, always set a limit. `crawlme.monzo.com` has pagination with
no end in sight, so an unlimited crawl may never finish:

```sh
uv run crawl --max-depth 3 https://crawlme.monzo.com/
```

## Module boundaries

- `crawler.py` decides what to visit: scope, dedup, limits. It knows nothing about argparse
  or stdout.
- `fetcher.py` handles HTTP for one URL. It doesn't parse HTML or decide scope.
- `parser.py` returns every crawlable link, off-site ones included. Filtering is the
  crawler's job.
- `cli.py` is the only place that wires the pieces together.

## Invariants

Breaking one of these causes bugs that are hard to spot:

- **No `await` in `Crawler._schedule()`**, or in `RateLimiter.wait()` before the slot is
  claimed. They have no locks because nothing else can run in between.
- **Schedule a page's links before calling `task_done()` for it.** Otherwise `Queue.join()`
  can return while there is still work to do.
- **`run()` waits on the workers as well as the queue**, so a crashed worker fails the crawl
  instead of hanging it.
- **Page fetches never follow redirects automatically.** The target goes through
  `_schedule()`, so it gets the same scope and dedup checks as any link. Only the robots.txt
  request follows redirects.
- **Links beyond `max_depth` are not added to `_seen`**, because a shallower page may still
  link to them.
- **URL normalisation stays lossless.** Don't strip trailing slashes or reorder query strings.
- **robots.txt failures follow RFC 9309**: 4xx means no rules, 5xx or a network error means
  disallow everything.
- **Results go to stdout, logs to stderr.**

## Conventions

- Python 3.11+, fully typed, 100-character lines.
- `httpx` is the only runtime dependency. Don't add others, and in particular no crawling
  framework such as Scrapy: the crawl logic is the point of the project.
- Prefer simple code to new abstractions. Comments explain why, not what.
- Write the failing test first. Tests use `FakeSite` from `tests/fakesite.py`, never the
  network, and should assert on `site.requests` where the requests made matter.
- A new CLI option needs a `Crawler` or `Fetcher` parameter, validation, tests and a line in
  the README options list.
- Commits follow Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`,
  `chore:`), with a body that says why.
