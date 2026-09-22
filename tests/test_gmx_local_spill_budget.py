"""Disk-boundary regressions without using the live dataset or network."""
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gmx_local_acquired_prepare as acquired
import gmx_local_report as reporter

MiB = 1024**2
GiB = 1024**3


class SpillBudget(unittest.TestCase):
    def config(self, **overrides):
        return {"minimum_free_bytes": 200 * MiB, "reserve_disk_fraction": 0.2,
                "maximum_dataset_bytes": 20 * GiB, **overrides}

    def test_near_disk_reserve_leaves_output_headroom(self):
        # The fractional reserve (400 MiB) exceeds the configured minimum.
        volume = SimpleNamespace(total=2000 * MiB, free=700 * MiB)
        for module in (acquired, reporter):
            with self.subTest(module=module.__name__):
                self.assertEqual(module.spill_cap_bytes(self.config(), volume, 0), 44 * MiB)
                with self.assertRaisesRegex(RuntimeError, "256 MiB output headroom"):
                    module.spill_cap_bytes(self.config(), SimpleNamespace(total=2000 * MiB, free=656 * MiB), 0)

    def test_dataset_ceiling_and_explicit_caps_bound_spill(self):
        volume = SimpleNamespace(total=100 * GiB, free=80 * GiB)
        for module, setting, default in ((acquired, "duckdb_prepare_max_temp_bytes", 10 * GiB),
                                         (reporter, "duckdb_report_max_temp_bytes", 8 * GiB)):
            with self.subTest(module=module.__name__):
                self.assertEqual(module.spill_cap_bytes(self.config(), volume, 20 * GiB - 300 * MiB), 44 * MiB)
                self.assertEqual(module.spill_cap_bytes(self.config(), volume, 0), default)
                self.assertEqual(module.spill_cap_bytes(self.config(**{setting: 1234567}), volume, 0), 1234567)
                for invalid in (True, False, 0, -1, 1.5, "1GB", None):
                    with self.assertRaisesRegex(ValueError, "positive integer"):
                        module.spill_cap_bytes(self.config(**{setting: invalid}), volume, 0)

    def test_preparation_reserves_spill_and_restores_allowance_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SimpleNamespace(root=Path(directory), config=self.config(), allowance=20 * GiB,
                                    guard=lambda size: None)
            def failed_output(path, value):
                self.assertEqual(store.allowance, 10 * GiB)
                raise RuntimeError("intentional output failure")
            store.save = failed_output
            connection = duckdb.connect()
            with patch.object(socket.socket, "connect", side_effect=AssertionError("Network disabled")), \
                 patch.object(acquired.shutil, "disk_usage", return_value=SimpleNamespace(total=100 * GiB, free=80 * GiB)), \
                 patch.object(duckdb, "connect", return_value=connection):
                with self.assertRaisesRegex(RuntimeError, "intentional output failure"):
                    acquired.prepare_acquired(store, [])
            self.assertEqual(store.allowance, 20 * GiB)
            with self.assertRaises(duckdb.ConnectionException):
                connection.execute("SELECT 1")

    def test_report_replay_uses_fresh_lower_cap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.config(data_root=str(root), duckdb_memory_limit="4GB",
                                 duckdb_report_memory_bytes=128 * MiB, duckdb_report_threads=2)
            (root / "config.json").write_text(json.dumps(config))
            (root / "checkpoints").mkdir()
            (root / "checkpoints/inventory.json").write_text(json.dumps([
                {"id": "pending", "protocol": "v2", "entity": "positionChanges", "start": 1704067200,
                 "end": 1704153600, "scope": "sample_day"}]))
            roomy = SimpleNamespace(total=100 * GiB, free=80 * GiB)
            # The second query session starts with only 44 MiB above headroom.
            tighter = SimpleNamespace(total=100 * GiB, free=20 * GiB + 300 * MiB)
            calls = 0
            def volume(_):
                nonlocal calls
                calls += 1
                # Calls 1 and 2 are initial cap and measured budget; call 3 is replay cap.
                return roomy if calls < 3 else tighter
            with patch.object(socket.socket, "connect", side_effect=AssertionError("Network disabled")), \
                 patch.object(reporter.shutil, "disk_usage", side_effect=volume):
                result = reporter.report(root)
            self.assertEqual(result["requested_task_count"], 1)
            self.assertEqual(result["report_query_resources"]["memory_limit_bytes"], 128 * MiB)
            self.assertEqual(result["report_query_resources"]["threads"], 2)
            sql = (root / "reports/query-setup.sql").read_text()
            self.assertIn("SET max_temp_directory_size = '46137344B'", sql)
            connection = duckdb.connect()
            try:
                connection.execute(sql)
                value, = connection.execute("SELECT current_setting('max_temp_directory_size')").fetchone()
                self.assertEqual(value, "44.0 MiB")
                self.assertEqual(connection.execute("SELECT current_setting('memory_limit'),current_setting('threads')").fetchone(),
                                 ("128.0 MiB", 2))
            finally:
                connection.close()

    def test_report_resources_are_finite_and_independent_of_collector_limit(self):
        self.assertEqual(reporter.query_resources({"duckdb_memory_limit": "4GB"}),
                         {"memory_limit_bytes": 12 * GiB, "threads": 4})
        for key, invalids in (("duckdb_report_memory_bytes", (True, False, 0, -1, 1.5, "12GB", None, 64 * GiB + 1)),
                              ("duckdb_report_threads", (True, False, 0, -1, 1.5, "4", None, 17))):
            for value in invalids:
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, key):
                    reporter.query_resources({key: value})

    def test_invalid_report_resources_preserve_published_snapshot_before_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.json").write_text(json.dumps(self.config(data_root=str(root), duckdb_report_memory_bytes=-1)))
            (root / "reports").mkdir()
            previous = b'{"report_started_at_utc":"earlier_snapshot"}\n'
            path = root / "reports/coverage-summary.json"
            path.write_bytes(previous)
            with patch.object(duckdb, "connect", side_effect=AssertionError("Must validate before connecting")):
                with self.assertRaisesRegex(ValueError, "duckdb_report_memory_bytes"):
                    reporter.report(root)
            self.assertEqual(path.read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
