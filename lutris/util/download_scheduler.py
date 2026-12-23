"""Process-wide admission control for file downloads.

The scheduler limits top-level transfers, not the range workers inside a
GOG transfer. A queued download waits on its existing downloader worker
thread, so starting and polling it never blocks the GTK main loop.
"""

import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit


class DownloadScheduler:
    """Bound concurrent transfers globally and per initial URL hostname.

    The first eligible waiter is admitted; a busy hostname cannot block work
    for a different hostname. Local/non-HTTP URLs use the global limit only.
    Redirects and internal range requests remain the downloader's responsibility.
    """

    def __init__(self, total_limit: int = 4, host_limit: int = 1) -> None:
        if total_limit < 1 or host_limit < 1:
            raise ValueError("Download limits must be positive")
        self.total_limit = total_limit
        self.host_limit = host_limit
        self._condition = threading.Condition()
        self._pending: list[tuple[object, str | None]] = []
        self._active = 0
        self._hosts: Counter[str] = Counter()

    @staticmethod
    def _host(url: str) -> str | None:
        try:
            parsed = urlsplit(url)
            if parsed.scheme in ("http", "https") and parsed.hostname:
                return parsed.hostname.rstrip(".").lower()
        except ValueError:
            pass
        return None

    def _eligible(self, host: str | None) -> bool:
        return host is None or self._hosts[host] < self.host_limit

    def wake(self) -> None:
        """Wake pending workers when a cancelled download sets its stop event."""
        with self._condition:
            self._condition.notify_all()

    def _acquire(self, host: str | None, stop: threading.Event) -> bool:
        token = object()
        entry = (token, host)
        with self._condition:
            self._pending.append(entry)
            try:
                while not stop.is_set():
                    if self._active < self.total_limit:
                        first = next((t for t, h in self._pending if self._eligible(h)), None)
                        if first is token:
                            self._active += 1
                            if host is not None:
                                self._hosts[host] += 1
                            return True
                    self._condition.wait()
                return False
            finally:
                self._pending.remove(entry)
                self._condition.notify_all()

    @contextmanager
    def admit(self, url: str, stop: threading.Event) -> Iterator[bool]:
        host = self._host(url)
        admitted = self._acquire(host, stop)
        try:
            yield admitted
        finally:
            if admitted:
                with self._condition:
                    self._active -= 1
                    if host is not None:
                        self._hosts[host] -= 1
                        if not self._hosts[host]:
                            del self._hosts[host]
                    self._condition.notify_all()
