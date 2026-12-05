## tests made by ai 

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import config


ENV = {
    "ATLAS_NNTP_HOST": "news.example.net",
    "ATLAS_NNTP_USER": "user",
    "ATLAS_NNTP_PASS": "pass",
}


class EnvConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config_file = Path(self.tmp.name) / "config.json"
        patcher = mock.patch.object(config, "config_file", self.config_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def write(self, data):
        self.config_file.write_text(json.dumps(data))

    def load(self, extra_env = None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ATLAS_")}
        env.update(ENV)
        env.update(extra_env or {})

        with mock.patch.dict(os.environ, env, clear = True):
            return config.load_config()

    def test_groups_saved_in_menu_survive_restart(self):
        self.write({"group": "alt.binaries.a", "groups": ["alt.binaries.a", "alt.binaries.b"]})

        cfg = self.load()

        self.assertEqual(cfg["groups"], ["alt.binaries.a", "alt.binaries.b"])
        self.assertEqual(cfg["group"], "alt.binaries.a")
        self.assertEqual(cfg["host"], "news.example.net")

    def test_save_config_then_load_keeps_groups(self):
        with mock.patch.object(config, "KEYRING_AVAILABLE", False):
            config.save_config("h", "u", "p", 563, "alt.binaries.x", groups = ["alt.binaries.x"])

        self.assertEqual(self.load()["groups"], ["alt.binaries.x"])

    def test_single_legacy_group_becomes_groups(self):
        self.write({"group": "alt.binaries.old"})

        self.assertEqual(self.load()["groups"], ["alt.binaries.old"])

    def test_no_config_file_means_no_groups(self):
        cfg = self.load()

        self.assertEqual(cfg["groups"], [])
        self.assertNotIn("api_key", cfg)

    def test_env_credentials_beat_file(self):
        self.write({"host": "old.example.net", "username": "old", "groups": ["alt.binaries.a"]})

        cfg = self.load()

        self.assertEqual(cfg["host"], "news.example.net")
        self.assertEqual(cfg["username"], "user")
        self.assertEqual(cfg["password"], "pass")

    def test_index_mode_env_wins_then_file_then_default(self):
        self.write({"index_mode": "backfill"})

        self.assertEqual(self.load({"ATLAS_INDEX_MODE": "live"})["index_mode"], "live")
        self.assertEqual(self.load()["index_mode"], "backfill")

        self.config_file.unlink()
        self.assertEqual(self.load()["index_mode"], "dynamic")

    def test_api_key_kept(self):
        self.write({"api_key": "abc"})

        self.assertEqual(self.load()["api_key"], "abc")

    def test_broken_config_file_is_ignored(self):
        self.config_file.write_text("{not json")

        self.assertEqual(self.load()["groups"], [])


if __name__ == "__main__":
    unittest.main()
