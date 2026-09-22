"""Focused accounting, timing and restart checks for the offline handoff slice.

GMX_REFERENCE_ROOT enables the real 8,069-row offline rebuild check. It uses the
existing data root, and validates repeatability without copying raw evidence.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch


MODULE = Path(__file__).resolve().parents[1] / "scripts/gmx_local_prepare.py"
spec = importlib.util.spec_from_file_location("prepare", MODULE)
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def event(identifier, block, txindex, change_type, after, delta, timestamp=None):
    return {"id": identifier, "positionKey": "key", "orderKey": identifier,
            "account": "0xA", "market": "market", "collateralToken": "USDC",
            "isLong": True, "block": block, "native_transaction_index": txindex,
            "timestamp": timestamp if timestamp is not None else block * 10,
            "type": change_type, "sizeInUsd": str(after), "sizeDeltaUsd": str(delta),
            "sizeInTokens": "1234567890123456789012345678901234567890123456789",
            "collateralAmount": "1234567", "recovery_account_case": "test"}


class AccountingAndTiming(unittest.TestCase):
    def test_same_block_close_reopen_retains_distinct_lifecycles(self):
        # Hash lexical order deliberately disagrees with native transaction order.
        rows = [event("original", 1, None, "increase", 100, 100),
                event("a-reopen", 2, 9, "increase", 200, 200),
                event("z-close", 2, 3, "decrease", 0, 100)]
        intervals, holdings = prepare.reconstruct_intervals(rows)
        self.assertEqual([r["gross_stored_size_usd_raw"] for r in intervals], ["100", "200"])
        self.assertEqual(holdings[0]["lifecycle_id"], "42161:v2:key:original")
        self.assertEqual(holdings[-1]["lifecycle_id"], "42161:v2:key:a-reopen")
        self.assertTrue(holdings[-1]["censored_at_account_cutoff"])
        self.assertFalse(intervals[-1]["reconciled_account_capital"])

    def test_unresolved_native_tie_and_unanchored_first_state_fail(self):
        for tied_index in (None, 3):
            rows = [event("opening", 1, 1, "increase", 100, 100),
                    event("close", 2, 3, "decrease", 0, 100),
                    event("reopen", 2, tied_index, "increase", 200, 200)]
            with self.assertRaisesRegex(ValueError, "ordering"):
                prepare.reconstruct_intervals(rows)
        with self.assertRaisesRegex(ValueError, "Unanchored"):
            prepare.reconstruct_intervals([event("carry-in", 1, 1, "increase", 200, 100)])

    def test_request_does_not_see_future_execution_or_same_second_action(self):
        rows = [event("prior", 1, 1, "increase", 100, 100, timestamp=10),
                event("same-second", 2, 1, "increase", 200, 100, timestamp=20),
                event("future", 3, 1, "increase", 300, 100, timestamp=30)]
        states, ambiguous = prepare.account_before_request(rows, "0xa", 20)
        self.assertEqual([row["id"] for row in states], ["prior"])
        self.assertTrue(ambiguous)

    def test_candle_completion_freshness_gaps_and_future_price_leakage(self):
        rows = [{"source_id": str(i), "period_seconds": 60,
                 "bar_end_timestamp": 60 * i, "close": str(100 + i)}
                for i in range(1, 9)]
        output = prepare.join_completed_candles(rows, 370, 60)
        self.assertEqual(output["input_candle_source_ids"], [str(i) for i in range(1, 7)])
        self.assertTrue(output["eligible_for_demo_statistics"])
        changed_future = [dict(row, close="999999999999999999") if row["bar_end_timestamp"] >= 370 else row
                          for row in rows]
        self.assertEqual(output, prepare.join_completed_candles(changed_future, 370, 60))
        at_boundary = prepare.join_completed_candles(rows, 360, 60)
        self.assertNotIn("6", at_boundary["input_candle_source_ids"])
        self.assertFalse(at_boundary["eligible_for_demo_statistics"])
        gap = prepare.join_completed_candles([row for row in rows if row["source_id"] != "4"], 490, 60)
        self.assertFalse(gap["eligible_for_demo_statistics"])
        self.assertIsNone(gap["stat_recent_return"])
        stale = prepare.join_completed_candles(rows, 600, 60)
        self.assertFalse(stale["eligible_for_demo_statistics"])

    def test_oracle_same_second_is_excluded_and_stale_not_filled(self):
        rows = [{"token": "0xToken", "block_timestamp": t,
                 "onchain_observation_block": t, "transaction_index": 1, "log_index": 2}
                for t in (10, 20, 30)]
        row, age, fresh = prepare.latest_oracle(rows, "0xtoken", 20, 5)
        self.assertEqual(row["block_timestamp"], 10)
        self.assertEqual(age, 10)
        self.assertFalse(fresh)

    def test_atomic_parquet_uint256_nulls_and_restart(self):
        import pyarrow.parquet as pq
        rows = [{"amount_raw": str(2 ** 256 - 1), "missing_fee": None,
                 "actual_zero_fee": "0", "timestamp": 1789255158}]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "state.parquet"
            original = prepare.write_parquet(target, rows)
            new_rows = [dict(rows[0], amount_raw="1")]
            with patch.object(prepare.os, "replace", side_effect=OSError("simulated interruption")):
                with self.assertRaises(OSError):
                    prepare.write_parquet(target, new_rows)
            self.assertEqual(pq.read_table(target).to_pylist(), rows)
            repeated = prepare.write_parquet(target, rows)
            self.assertEqual(original, repeated)
            self.assertFalse(target.with_suffix(".parquet.tmp").exists())


@unittest.skipUnless(os.environ.get("GMX_REFERENCE_ROOT"), "set GMX_REFERENCE_ROOT for real evidence rebuild")
class RealEvidenceRebuild(unittest.TestCase):
    def test_offline_restart_exact_values_flags_censoring_and_no_leakage(self):
        import pyarrow.parquet as pq
        reference = Path(os.environ["GMX_REFERENCE_ROOT"]).resolve()
        data_root = Path(os.environ["GMX_DATA_ROOT"]).resolve()
        before = {str(path): prepare.file_hash(path) for path in reference.rglob("*") if path.is_file()}
        with patch.object(socket.socket, "connect", side_effect=AssertionError("network disabled")), \
             patch.object(socket, "create_connection", side_effect=AssertionError("network disabled")):
            first = prepare.prepare(data_root, reference)
            second = prepare.prepare(data_root, reference)
        self.assertEqual(first, second)
        after = {str(path): prepare.file_hash(path) for path in reference.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        def read(relative):
            return pq.read_table(data_root / relative).to_pylist()
        candles = read("tables/reference_evidence/candles.parquet")
        self.assertEqual(len(candles), 6071)
        flagged = [row for row in candles if not row["passes_conventional_ohlc_screen"]]
        self.assertEqual(len(flagged), 6)
        self.assertTrue(all(row["open_equals_prior_close_where_checked"] for row in flagged))
        positions = read("tables/reference_evidence/position_events.parquet")
        self.assertEqual(len({row["source_id"] for row in positions}), 8069)
        raw_by_id = {}
        for relative in prepare.CASE_FILES.values():
            raw_by_id.update({row["id"]: row for row in prepare.read_json(reference / relative)["rows"]})
        for row in positions:
            for field in ("sizeInUsd", "sizeInTokens", "collateralAmount", "feesAmount", "basePnlUsd"):
                self.assertEqual(row[field], raw_by_id[row["id"]][field])
        lifecycle = read("derived/reference_evidence/position_lifecycles.parquet")
        self.assertEqual(sum(not row["observed_closed"] for row in lifecycle), 5)
        candidates = read("derived/reference_evidence/gate_candidates.parquet")
        forbidden = {"executionPrice", "pnlUsd", "position_liquidated", "assessment_timestamp", "observed_execution_timestamp"}
        self.assertTrue(all(not forbidden.intersection(row) for row in candidates))
        features = read("derived/reference_evidence/features_demo.parquet")
        for row in features:
            self.assertLess(row["latest_candle_end_timestamp"], row["information_cutoff_timestamp"])
        self.assertEqual(first["eligibility"]["btc_eth_audited_gate_candidates"], 2)


if __name__ == "__main__":
    unittest.main()
