## tests made by ai 

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nntp import NNTPTemporaryError

import bg_indexer


GROUP = "alt.binaries.test"


class FakeClient:
    connect_error = None

    def __init__(self, **kwargs):
        self.server = None

    def connect(self):
        if FakeClient.connect_error:
            raise FakeClient.connect_error

        self.server = object()

    def disconnect(self):
        self.server = None

    def update_credentials(self, *args):
        pass


class FakeIndexer:
    #list of exceptions (or None for success), one per index_group call
    script = []

    def __init__(self, client, mode = "dynamic"):
        self.mode = mode
        self.state = {}
        self.calls = 0
        self.last_batch_articles = 0
        self.last_batch_bytes = 0
        self.last_batch_releases = 0
        FakeIndexer.instance = self

    def index_group(self, group):
        self.calls += 1
        outcome = FakeIndexer.script.pop(0) if FakeIndexer.script else None

        if outcome:
            raise outcome

    def all_idle(self, groups):
        return False

    def is_idle(self, group):
        return False

    def is_backfilling(self, group):
        return False


class IndexerLoopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)

        self.statuses = []
        self.sleeps = []
        self.config = {"host": "h", "username": "u", "password": "p", "port": 563, "groups": [GROUP]}

        FakeClient.connect_error = None
        FakeIndexer.script = []

        patches = [
            mock.patch.object(bg_indexer, "PID_FILE", base / "bg_indexer.pid"),
            mock.patch.object(bg_indexer, "STATUS_FILE", base / "status.json"),
            mock.patch.object(bg_indexer, "STATS_FILE", base / "stats.json"),
            mock.patch.object(bg_indexer, "create_db", lambda: None),
            mock.patch.object(bg_indexer, "sab_available", lambda: False),
            mock.patch.object(bg_indexer, "NNTPClient", FakeClient),
            mock.patch.object(bg_indexer, "Indexer", FakeIndexer),
            mock.patch.object(bg_indexer, "update_status", self.record_status),
            mock.patch.object(bg_indexer, "idle_sleep", lambda secs, stopped: self.sleeps.append(secs)),
            mock.patch.object(bg_indexer.time, "sleep", lambda secs: None),
            mock.patch.object(bg_indexer.signal, "signal", lambda *a: None),
        ]

        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def record_status(self, running, group, indexer, idle = False, status = "running", error = False, errors = 0, message = ""):
        self.statuses.append({"running": running, "status": status, "error": error, "message": message})

    def run_loop(self, iterations):
        #load_config is called once at startup, then once per loop; None stops the loop
        configs = [self.config] * (iterations + 1) + [None]

        with mock.patch.object(bg_indexer, "load_config", side_effect = configs):
            bg_indexer.main()

    def test_account_error_waits_instead_of_skipping_groups(self):
        FakeClient.connect_error = NNTPTemporaryError(482, "Your block account is fully used")

        self.run_loop(3)

        errors = [s for s in self.statuses if s["status"] == "error" and s["running"]]
        self.assertTrue(errors)
        self.assertIn("482", errors[0]["message"])
        self.assertEqual(self.sleeps.count(bg_indexer.ACCOUNT_RETRY), 3)
        self.assertFalse(any("failing" in s["message"] for s in self.statuses))

    def test_account_recovers_after_top_up(self):
        FakeClient.connect_error = NNTPTemporaryError(482, "Your block account is fully used")
        calls = []

        def load_config():
            calls.append(1)

            #startup, then a loop that hits 482, then a loop after the block is topped up, then stop
            if len(calls) == 3:
                FakeClient.connect_error = None

            return self.config if len(calls) <= 3 else None

        with mock.patch.object(bg_indexer, "load_config", side_effect = load_config):
            bg_indexer.main()

        self.assertEqual(FakeIndexer.instance.calls, 1)
        running = [s for s in self.statuses if s["running"]]
        self.assertEqual(running[-1]["status"], "running")
        self.assertFalse(running[-1]["error"])
        self.assertEqual(running[-1]["message"], "")

    def test_failed_group_is_retried_after_cooldown(self):
        FakeIndexer.script = [RuntimeError("boom")] * 3

        with mock.patch.object(bg_indexer, "FAILED_RETRY", 0):
            self.run_loop(4)

        #3 failures, then the retry succeeds
        self.assertEqual(FakeIndexer.instance.calls, 4)
        self.assertTrue(any("failing" in s["message"] for s in self.statuses))
        running = [s for s in self.statuses if s["running"]]
        self.assertEqual(running[-1]["status"], "running")
        self.assertEqual(running[-1]["message"], "")

    def test_failed_group_waits_out_cooldown(self):
        FakeIndexer.script = [RuntimeError("boom")] * 3

        self.run_loop(6)

        #still cooling down, so no 4th attempt
        self.assertEqual(FakeIndexer.instance.calls, 3)

    def test_is_account_error(self):
        self.assertTrue(bg_indexer.is_account_error(NNTPTemporaryError(481, "auth failed")))
        self.assertTrue(bg_indexer.is_account_error(NNTPTemporaryError(482, "quota")))
        self.assertFalse(bg_indexer.is_account_error(NNTPTemporaryError(411, "no such group")))
        self.assertFalse(bg_indexer.is_account_error(OSError("timeout")))


if __name__ == "__main__":
    unittest.main()
