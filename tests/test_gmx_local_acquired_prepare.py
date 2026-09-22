"""Offline regressions for incomplete-history and request-time boundaries."""
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gmx_local_acquired_prepare as acquired


class CapturingStore:
    def __init__(self, root):
        self.root = root
        self.config = {"duckdb_memory_limit": "128MB", "minimum_free_bytes": 0,
                       "reserve_disk_fraction": 0, "maximum_dataset_bytes": 1024**4}
        self.writes = {}
        self.saved = {}

    def checkpoint_path(self, task):
        return "checkpoints/chunks/" + acquired.digest(task["id"].encode()) + ".json"

    def guard(self, size):
        pass

    def write_bytes(self, path, body, **kwargs):
        if path in self.writes and self.writes[path] != body:
            raise AssertionError("An immutable generation changed on repeat")
        self.writes[path] = body

    def save(self, path, value):
        self.saved[path] = value

    def table(self, manifest, name):
        return [row for part in manifest["files"].get(name, [])
                for row in pq.read_table(io.BytesIO(self.writes[part["path"]])).to_pylist()]


class AcquiredBoundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "checkpoints/chunks").mkdir(parents=True)
        self.store = CapturingStore(self.root)
        self.start = 1704067200
        self.task = {"id": "sample", "protocol": "v2", "entity": "positionChanges",
                     "start": self.start, "end": self.start + 100,
                     "where": {"market_in": ["0xmarket"]}, "scope": "sample_day"}
        self.network = patch.object(socket.socket, "connect", side_effect=AssertionError("Network disabled"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def position(self, identity, order, timestamp, block, size, delta, change="increase"):
        return {"source_identity": "42161:v2:positionChanges:" + identity,
                "id": identity, "account": "0xaccount", "positionKey": "key", "orderKey": order,
                "market": "0xmarket", "collateralToken": "0xtoken", "isLong": True,
                "type": change, "sizeInUsd": str(size), "sizeInTokens": "1", "sizeDeltaUsd": str(delta),
                "collateralAmount": str(2**255), "block": block, "timestamp": self.start + timestamp}

    def commit(self, task, rows):
        relative = task["id"] + ".parquet"
        pq.write_table(pa.Table.from_pylist(rows), self.root / relative, compression="zstd")
        cp = {"status": "complete", "complete_indexed_extraction": True,
              "pages": [{"parquet_ref": relative, "rows": len(rows)}]}
        (self.root / self.store.checkpoint_path(task)).write_text(json.dumps(cp))

    def test_conflicting_prior_and_future_amendment_never_become_supported_inputs(self):
        self.commit(self.task, [self.position("prior", "old", 10, 1, 100, 100),
                               self.position("prior", "old", 10, 1, 101, 100),
                               self.position("current", "new", 40, 2, 150, 50)])
        task = {"id": "actions", "protocol": "v2", "entity": "tradeActions"}
        common = {"orderKey": "new", "account": "0xaccount", "marketAddress": "0xmarket", "positionKey": "key"}
        self.commit(task, [dict(common, id="created", eventName="OrderCreated", timestamp=self.start + 20, sizeDeltaUsd="50"),
                           dict(common, id="updated", eventName="OrderUpdated", timestamp=self.start + 50, sizeDeltaUsd="60")])
        result = acquired.prepare_acquired(self.store, [self.task, task])
        candidate = next(r for r in self.store.table(result, "gate_candidates") if r["order_key"] == "new")
        outcome = next(r for r in self.store.table(result, "observed_outcomes") if r["candidate_id"] == candidate["candidate_id"])
        self.assertEqual(result["source_counts"]["unique_positions"], 2)
        self.assertEqual(result["source_counts"]["conflicting_positions"], 1)
        self.assertTrue(candidate["request_time_known"])
        self.assertFalse(candidate["selected_position_pre_request_state_supported"])
        self.assertEqual(candidate["requested_size_delta_usd_raw"], "50")
        self.assertEqual(outcome["observed_amendment_count"], 1)
        for field in ("observed_amendment_count", "order_group_has_multiple_unresolved_execution_parts",
                      "execution_timestamp", "terminal_timestamp", "liquidation_label"):
            self.assertNotIn(field, candidate)
        self.assertTrue(all(r["collateral_amount_raw"] == str(2**255)
                            for r in self.store.table(result, "position_state_observations")))
        self.assertEqual(result, acquired.prepare_acquired(self.store, [self.task, task]))

    def test_sampled_apparent_opening_is_carry_in_unresolved(self):
        self.commit(self.task, [self.position("open", "o", 10, 1, 100, 100),
                               self.position("close", "c", 40, 2, 0, 100, "decrease")])
        result = acquired.prepare_acquired(self.store, [self.task])
        lifecycle, = self.store.table(result, "tentative_lifecycles")
        self.assertTrue(lifecycle["terminal_zero_observed"])
        self.assertTrue(lifecycle["carry_in_state_unresolved"])
        self.assertFalse(lifecycle["opening_anchored"])
        self.assertFalse(lifecycle["adequate_lifecycle_outcome_followup"])
        self.assertFalse(any(r["reconstructed_defined_account_exposure"]
                             for r in self.store.table(result, "account_state_intervals")))

    def test_same_block_close_reopen_requires_native_order(self):
        self.commit(self.task, [self.position("open", "o", 10, 1, 100, 100),
                               self.position("a-close", "c", 40, 2, 0, 100, "decrease"),
                               self.position("z-reopen", "r", 40, 2, 50, 50)])
        result = acquired.prepare_acquired(self.store, [self.task])
        tied = [r for r in self.store.table(result, "position_state_observations") if r["block"] == 2]
        self.assertEqual(len(tied), 2)
        self.assertTrue(all(r["fragment_id"] is None and not r["relative_event_order_supported"] for r in tied))
        lifecycle, = self.store.table(result, "tentative_lifecycles")
        self.assertEqual(lifecycle["observed_or_censored"], "censored_fragment")
        self.assertFalse(lifecycle["terminal_zero_observed"])

    def test_all_market_account_inception_is_required_for_portfolio_coverage(self):
        self.commit(self.task, [self.position("open", "o", 10, 1, 100, 100)])
        source_start = acquired.epoch("2023-07-13T00:00:00Z")
        self.task["start"] = source_start
        self.task["where"] = {"account_in": ["0xaccount"], "market_in": ["0xmarket"]}
        self.task["scope"] = "cohort_full_history_positionChanges"
        coverage = acquired.Coverage(self.store, [self.task], [])
        self.assertFalse(coverage.account_from_inception("0xaccount", self.start + 20))
        del self.task["where"]["market_in"]
        coverage = acquired.Coverage(self.store, [self.task], [])
        self.assertTrue(coverage.account_from_inception("0xaccount", self.start + 20))
        self.assertFalse(coverage.account_from_inception("another-account", self.start + 20))


if __name__ == "__main__":
    unittest.main()
