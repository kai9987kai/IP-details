import tempfile
import time
import unittest
from io import BytesIO
from pathlib import Path
from threading import Event, get_ident
from unittest.mock import Mock
from urllib.error import HTTPError

from core.jobs import Jobs
from core.tiles import PNG, WEEK, TileStore, project, unproject


class JobTests(unittest.TestCase):
    @staticmethod
    def wait(jobs, condition):
        end = time.monotonic() + 2
        while not condition() and time.monotonic() < end:
            jobs.poll()
            time.sleep(0.002)
        if not condition():
            raise AssertionError("Worker timed out")

    def test_stale_result_cannot_win(self):
        jobs, hold = Jobs(), Event()
        owner, seen = get_ident(), []
        jobs.submit("lookup", lambda stop: hold.wait(2) and "old", seen.append, self.fail)
        jobs.submit(
            "lookup", lambda stop: "new", lambda result: seen.append((result, get_ident())), self.fail
        )
        self.wait(jobs, lambda: bool(seen))
        hold.set()
        self.wait(jobs, lambda: jobs.results.empty())
        self.assertEqual(seen, [("new", owner)])

    def test_timeout_and_worker_errors(self):
        jobs = Jobs(clock=lambda: 0)
        errors = []
        jobs.submit("lookup", lambda stop: stop.wait(2), self.fail, errors.append, timeout=0)
        jobs.poll()
        self.assertIn("timed out", errors[0])

        def fail(stop):
            raise OSError("access_key=secret")

        jobs.submit("dns", fail, self.fail, errors.append)
        self.wait(jobs, lambda: len(errors) == 2)
        self.assertNotIn("secret", str(errors))
        self.assertEqual(jobs.active, {})

    def test_cancelled_callback_never_delivered(self):
        jobs, done, started = Jobs(), Mock(), Event()
        jobs.submit("lookup", lambda stop: started.set() or stop.wait(2), done, done)
        self.assertTrue(started.wait(2))
        jobs.cancel_all()
        result = jobs.results.get(timeout=2)
        jobs.results.put(result)
        jobs.poll()
        done.assert_not_called()


class TileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.open = Mock()
        self.now = 0
        self.cache = TileStore(self.directory, opener=self.open, clock=lambda: self.now)
        self.png = PNG + b"\x00\x00\x00\rIHDR\x00\x00\x01\x00\x00\x00\x01\x00"
        self.key = (10, 486, 390)

    def prepare(self, data=None, **headers):
        response = BytesIO(data or self.png)
        response.headers = headers
        self.open.return_value = response

    def test_projection_roundtrip(self):
        for zoom in (2, 10, 17):
            for lat, lon in ((0, 0), (85, -179.9), (-73.22, 110), (23.5, 179.9)):
                out = unproject(*project(lat, lon, zoom), zoom)
                self.assertAlmostEqual(lat, out[0], places=6)
                self.assertAlmostEqual(lon, out[1], places=6)
        self.assertAlmostEqual(unproject(*project(90, 20, 8), 8)[0], 85.05112878)

    def test_cache_and_validation(self):
        self.prepare(**{"Cache-Control": "public, max-age=600", "ETag": '"test"'})
        self.assertEqual(self.cache.get(self.key), self.png)
        request = self.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://tile.openstreetmap.org/10/486/390.png")
        self.assertIn("IP-Details", request.get_header("User-agent"))
        self.assertFalse(request.has_header("Referer"))
        self.now += 599
        self.assertEqual(self.cache.get(self.key), self.png)
        self.open.assert_called_once()
        self.now += 2
        self.open.side_effect = HTTPError("https://test.example", 304, "", {}, None)
        self.assertEqual(self.cache.get(self.key), self.png)
        self.assertEqual(self.open.call_args.args[0].get_header("If-none-match"), '"test"')
        self.now += WEEK - 1
        self.assertEqual(self.cache.get(self.key), self.png)
        self.assertEqual(self.open.call_count, 2)
        other = self.directory / "unrelated.png"
        other.write_bytes(b"x")
        self.cache.clear()
        self.assertEqual(list(self.directory.iterdir()), [other])

    def test_no_store(self):
        self.prepare(**{"Cache-Control": "no-store"})
        self.assertEqual(self.cache.get(self.key), self.png)
        self.assertFalse(list(self.directory.iterdir()))

    def test_clear_during_transfer(self):
        self.prepare()
        self.open.side_effect = lambda *a, **kw: self.cache.clear() or self.open.return_value
        self.assertEqual(self.cache.get(self.key), self.png)
        self.assertFalse(list(self.directory.iterdir()))

    def test_bad_tile_rejected(self):
        for bad in ((18, 2, 3), (4, -1, 0), (5, 2, 32)):
            with self.assertRaises(ValueError):
                self.cache.get(bad)
        self.open.assert_not_called()
        self.prepare(b"invalid")
        with self.assertRaises(ValueError):
            self.cache.get(self.key)
        self.assertFalse(list(self.directory.iterdir()))


if __name__ == "__main__":
    unittest.main()
