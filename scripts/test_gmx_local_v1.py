"""Focused V1 adapter checks; set GMX_REFERENCE_ROOT for retained audit replay."""
import copy
import json
import os
from pathlib import Path
import unittest

import gmx_local_v1 as v1


class V1AdapterTests(unittest.TestCase):
    def setUp(self):
        self.config = {"chain_id": 42161, "study_start_utc": "2021-09-13T00:00:00Z",
                       "study_end_exclusive_utc": "2026-09-13T00:00:00Z",
                       "followup_end_exclusive_utc": "2026-09-14T00:00:00Z"}

    def test_fixed_bounds_and_no_duplicate_partitions(self):
        tasks = v1.initial_tasks(self.config)
        self.assertEqual(len(tasks), len({t["id"] for t in tasks}))
        for entity in ("chainlinkPrices", "fastPrices", "fundingRates"):
            for asset in v1.TOKENS:
                spans = [(t["start"], t["end"]) for t in tasks if t["entity"] == entity and t["asset"] == asset]
                self.assertEqual(spans[0][0], v1.epoch("2021-08-01T00:00:00Z"))
                self.assertEqual(spans[-1][1], v1.epoch(self.config["followup_end_exclusive_utc"]))
                self.assertTrue(all(a[1] == b[0] for a, b in zip(spans, spans[1:])))
        chain = [t for t in tasks if t["dialect"] == "rpc_logs"]
        self.assertEqual(chain[0]["from_block"], 0)
        self.assertEqual(chain[0]["scope"], "prehistory")
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(chain, chain[1:])))
        with self.assertRaises(ValueError):
            v1.initial_tasks({**self.config, "followup_end_exclusive_utc": None})

    def test_source_periods_and_availability(self):
        for task in v1.graph_tasks(self.config):
            funding = task["entity"] == "fundingRates"
            self.assertEqual(task["where"]["period"], "daily" if funding else "any")
            self.assertIn("period", task["enum_fields"])
            row = v1.normalise_row(task, {"id": "test-row", "token": task["where"]["token"], "value": str(2**255), "timestamp": task["start"]})
            self.assertEqual(row["value"], str(2**255))
            self.assertIsNone(row["public_available_at"])
            if funding:
                self.assertFalse(row["eligible_exact_accrual_path"])

    def test_range_boundaries_and_shrinking(self):
        request = v1.log_request({}, 100, 20, 115)
        self.assertEqual(request["params"][0]["fromBlock"], hex(100))
        self.assertEqual(request["params"][0]["toBlock"], hex(114))
        self.assertNotIn("topics", request["params"][0])
        self.assertEqual(v1.adaptive_span(1000, row_count=0), 8000)
        self.assertEqual(v1.adaptive_span(1000, success=False), 500)
        self.assertEqual(v1.adaptive_span(1, success=False), 1)
        self.assertLessEqual(v1.adaptive_span(500000, row_count=0), 1000000)

    def _log(self, topic, words):
        return {"address": v1.VAULT, "removed": False, "transactionHash": "0x" + "ab" * 32,
                "blockHash": "0x" + "cd" * 32, "blockNumber": "0x64", "transactionIndex": "0x1",
                "logIndex": "0x2", "topics": [topic], "data": "0x" + "".join(f"{v:064x}" for v in words)}

    def test_exact_signed_and_unsigned_decoding(self):
        topic = next(t for t, (name, _) in v1.EVENT_LAYOUTS.items() if name == "UpdatePosition")
        raw = self._log(topic, [0, 2**256 - 1, 0, 0, 0, 0, 2**256 - 123])
        v1.validate_logs({}, [raw], 100, 101)
        row = v1.normalize_log({}, raw)
        self.assertEqual(row["size"], str(2**256 - 1))
        self.assertEqual(row["realisedPnl"], "-123")
        self.assertIsNone(row["timestamp"])
        self.assertIsNone(row["is_btc_eth_event"])
        self.assertEqual(row["data_raw"], raw["data"])

    def test_invalid_unknown_and_duplicate_rows_preserved_or_rejected(self):
        raw = self._log("0x" + "ef" * 32, [123])
        row = v1.normalize_log({}, raw)
        self.assertEqual(row["abi_status"], "unknown-event-signature")
        self.assertEqual(row["data_raw"], raw["data"])
        with self.assertRaises(ValueError):
            v1.validate_logs({}, [raw, raw], 100, 101)
        with self.assertRaises(ValueError):
            v1.validate_logs({}, [raw], 101, 102)
        removed = copy.deepcopy(raw)
        removed["removed"] = True
        with self.assertRaises(ValueError):
            v1.validate_logs({}, [removed], 100, 101)
        topic = next(t for t, (name, _) in v1.EVENT_LAYOUTS.items() if name == "UpdatePnl")
        malformed = self._log(topic, [0, 2, 100])
        self.assertEqual(v1.normalize_log({}, malformed)["abi_status"], "invalid-known-layout")

    @unittest.skipUnless(os.environ.get("GMX_REFERENCE_ROOT"), "Set GMX_REFERENCE_ROOT for frozen source replay")
    def test_frozen_audit_event_fields(self):
        root = Path(os.environ["GMX_REFERENCE_ROOT"]) / ".local/gmx-audit/v1/evidence"
        reference = {(e["tx"], e["log"]): e for e in json.loads((root / "parsed-events.json").read_text())}
        log_count = check_count = 0
        for path in sorted(root.glob("logs-*.response.json")):
            lo, hi = map(int, path.name.removeprefix("logs-").split(".")[0].split("-"))
            logs = json.loads(path.read_text())[0]["result"]
            v1.validate_logs({}, logs, lo, hi + 1)
            for log in logs:
                row = v1.normalize_log({}, log)
                self.assertEqual(row["abi_status"], "matched-retained-historical-signature")
                log_count += 1
                prior = reference.get((log["transactionHash"], int(log["logIndex"], 16)))
                if prior:
                    for field, value in prior.items():
                        if field in ("raw", "block", "tx", "log", "name"):
                            continue
                        expected = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
                        self.assertEqual(row[field], expected)
                        check_count += 1
        self.assertEqual(log_count, 6448)
        self.assertEqual(check_count, 13496)


if __name__ == "__main__":
    unittest.main()
