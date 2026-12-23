"""Regression coverage for download admission shared across callers."""

import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lutris.util.download_scheduler import DownloadScheduler
from lutris.util.downloader import BaseDownloader, SimpleDownloader


def wait_for(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for download worker")
        time.sleep(0.005)


class ControlledDownloader(SimpleDownloader):
    """Uses the real start/cancel/join path but a controllable transfer."""

    def __init__(self, url, dest, fail=False):
        super().__init__(url, str(dest), overwrite=True)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.fail = fail

    def async_download(self):
        self.entered.set()
        if not self.release.wait(5):
            self.on_download_failed(TimeoutError("fixture did not release"))
        elif self.stop_request.is_set():
            return
        elif self.fail:
            raise RuntimeError("fixture failure")
        else:
            self.file_pointer.write(b"validated")
            self.downloaded_size = self.full_size = 9
            self.on_download_completed()


class TestSharedDownloadScheduler(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.scheduler = DownloadScheduler(total_limit=2, host_limit=1)
        self.patch = patch("lutris.util.downloader.DOWNLOAD_SCHEDULER", self.scheduler)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.downloaders = []
        self.addCleanup(self.stop_workers)

    def downloader(self, url, name, fail=False):
        dl = ControlledDownloader(url, self.root / name, fail=fail)
        self.downloaders.append(dl)
        return dl

    def pending(self, count):
        def check():
            with self.scheduler._condition:
                return len(self.scheduler._pending) == count

        wait_for(check)

    def stop_workers(self):
        for dl in self.downloaders:
            if dl.thread is not None and dl.thread.is_alive():
                dl.cancel()
                dl.release.set()
        for dl in self.downloaders:
            if dl.thread is not None:
                dl.thread.join(6)
                self.assertFalse(dl.thread.is_alive())

    def test_host_limit_and_other_hosts_not_blocked(self):
        a = self.downloader("https://example.com/a", "a")
        b = self.downloader("https://EXAMPLE.com:443/b", "b")
        c = self.downloader("https://other.example/c", "c")
        a.start()
        self.assertTrue(a.entered.wait(3))
        b.start()
        self.pending(1)
        c.start()
        self.assertTrue(c.entered.wait(3))
        self.assertFalse(b.entered.is_set())
        self.assertFalse(Path(b.dest).exists())
        a.release.set()
        self.assertTrue(a.join())
        self.assertTrue(b.entered.wait(3))
        b.release.set()
        c.release.set()
        self.assertTrue(b.join())
        self.assertTrue(c.join())
        self.assertEqual(Path(b.dest).read_bytes(), b"validated")

    def test_global_limit(self):
        a = self.downloader("https://one.example/a", "a")
        b = self.downloader("https://two.example/b", "b")
        c = self.downloader("https://three.example/c", "c")
        a.start()
        self.assertTrue(a.entered.wait(3))
        b.start()
        self.assertTrue(b.entered.wait(3))
        c.start()
        self.pending(1)
        self.assertFalse(c.entered.is_set())
        a.release.set()
        self.assertTrue(a.join())
        self.assertTrue(c.entered.wait(3))
        b.release.set()
        c.release.set()
        self.assertTrue(b.join())
        self.assertTrue(c.join())

    def test_cancel_pending_preserves_existing_destination_and_wakes_join(self):
        a = self.downloader("https://example.com/a", "a")
        b = self.downloader("https://example.com/b", "b")
        Path(b.dest).write_bytes(b"existing partial or complete")
        a.start()
        self.assertTrue(a.entered.wait(3))
        b.start()
        self.pending(1)
        b.cancel()
        self.assertFalse(b.join())
        b.thread.join(3)
        self.assertFalse(b.thread.is_alive())
        self.assertFalse(b.entered.is_set())
        self.assertEqual(Path(b.dest).read_bytes(), b"existing partial or complete")
        self.pending(0)
        a.release.set()
        self.assertTrue(a.join())

    def test_failed_transfer_releases_host_slot(self):
        a = self.downloader("https://example.com/a", "a", fail=True)
        b = self.downloader("https://example.com/b", "b")
        a.start()
        self.assertTrue(a.entered.wait(3))
        b.start()
        self.pending(1)
        a.release.set()
        with self.assertRaisesRegex(RuntimeError, "fixture failure"):
            a.join()
        self.assertTrue(b.entered.wait(3))
        b.release.set()
        self.assertTrue(b.join())

    def test_prepare_failure_becomes_terminal_and_releases_slot(self):
        a = self.downloader("https://example.com/a", "a")
        b = self.downloader("https://example.com/b", "b")
        with patch.object(a, "_prepare_destination", side_effect=PermissionError("read-only")):
            a.start()
            with self.assertRaisesRegex(PermissionError, "read-only"):
                a.join()
        self.assertEqual(a.state, BaseDownloader.ERROR)
        b.start()
        self.assertTrue(b.entered.wait(3))
        b.release.set()
        self.assertTrue(b.join())

    def test_queued_cancel_followed_by_restart_does_not_run_stale_attempt(self):
        a = self.downloader("https://example.com/a", "a")
        b = self.downloader("https://example.com/b", "b")
        a.start()
        self.assertTrue(a.entered.wait(3))
        b.start()
        self.pending(1)
        b.cancel()
        cancelled_thread = b.thread
        b.reset()
        b.start()
        cancelled_thread.join(3)
        self.assertFalse(cancelled_thread.is_alive())
        self.pending(1)
        self.assertFalse(b.entered.is_set())
        a.release.set()
        self.assertTrue(a.join())
        self.assertTrue(b.entered.wait(3))
        b.release.set()
        self.assertTrue(b.join())


class TestLoopbackDownloads(TestCase):
    def test_real_http_requests_share_host_slot(self):
        import http.server

        import requests

        first_connected = threading.Event()
        second_connected = threading.Event()
        release_first = threading.Event()
        payload = b"known payload" * 1000

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                if self.path == "/one":
                    first_connected.set()
                    if not release_first.wait(5):
                        self.send_error(503)
                        return
                elif self.path == "/two":
                    second_connected.set()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        with TemporaryDirectory() as tmp, requests.Session() as session:
            session.trust_env = False
            url = "http://127.0.0.1:%s" % server.server_port
            first = SimpleDownloader(url + "/one", str(Path(tmp) / "one"), session=session)
            second = SimpleDownloader(url + "/two", str(Path(tmp) / "two"), session=session)
            scheduler = DownloadScheduler()
            with patch("lutris.util.downloader.DOWNLOAD_SCHEDULER", scheduler):
                try:
                    first.start()
                    self.assertTrue(first_connected.wait(3))
                    second.start()

                    def queued():
                        with scheduler._condition:
                            return len(scheduler._pending) == 1

                    wait_for(queued)
                    self.assertFalse(second_connected.is_set())
                    self.assertFalse(Path(second.dest).exists())
                    release_first.set()
                    self.assertTrue(first.join())
                    self.assertTrue(second_connected.wait(3))
                    self.assertTrue(second.join())
                    self.assertEqual(Path(first.dest).read_bytes(), payload)
                    self.assertEqual(Path(second.dest).read_bytes(), payload)
                finally:
                    release_first.set()
                    for dl in (first, second):
                        if dl.state == dl.DOWNLOADING:
                            dl.cancel()
                        if dl.thread:
                            dl.thread.join(6)
                            self.assertFalse(dl.thread.is_alive())
