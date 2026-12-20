"""One console for the whole app, routable per job.

Every module prints through `console`. By default that is the terminal. The API server runs each job inside
`log_to(job_console)`, which redirects everything printed *in that job's thread/context* to the job's log, without
replacing a module global (which other modules may have imported by value, and which is not safe with several jobs).
"""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager

from rich.console import Console

_terminal = Console()
_current: contextvars.ContextVar[Console] = contextvars.ContextVar("console", default=_terminal)


class _ConsoleProxy:
    """Behaves like a rich Console; forwards to the console active in the current context."""

    def __getattr__(self, name: str):
        return getattr(_current.get(), name)


console = _ConsoleProxy()


@contextmanager
def log_to(target: Console) -> Iterator[None]:
    token = _current.set(target)
    try:
        yield
    finally:
        _current.reset(token)
