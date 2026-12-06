import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gmx import v2_position_changes as source_v2
from gmx.v2_position_changes import normalize, _integer

TOKEN = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"


def fixture():
    # Exact audited $1,000 opening, including the gross/net same-name distinction.
    p = dict(account="0x" + "a" * 40, market="0x" + "b" * 40, position_key="0x" + "c" * 64,
             order_key="0x" + "d" * 64, is_long=False, asset="ETH", event_name="increase",
             source_identity="42161:v2:positionChanges:example", payload_sha256="e" * 64,
             block_number=392246798, timestamp_seconds=1761145934,
             size_delta_usd_raw=str(1000 * 10**30), source_size_usd_raw=str(1000 * 10**30),
             collateral_amount_raw="9639969", collateral_delta_raw="9639969", collateral_token=TOKEN,
             native_order_available=False, source_values_json=json.dumps({"collateralTokenPriceMin": "999912896960584000000000", "feesAmount": "360031", "basePnlUsd": "0"}))
    created = {**p, "source_identity": "created", "event_name": "OrderCreated", "timestamp_seconds": 1761145932,
               "source_values_json": json.dumps({"initialCollateralDeltaAmount": "10000000", "initialCollateralTokenAddress": TOKEN, "swapPath": "[]"})}
    executed = {**p, "source_identity": "executed", "event_name": "OrderExecuted",
                "source_values_json": json.dumps({"orderType": "2", "initialCollateralDeltaAmount": "9639969", "positionFeeAmount": "400034", "traderDiscountAmount": "40003", "fundingFeeAmount": "0", "borrowingFeeAmount": "0"})}
    return p, [created, executed]


class SourceV2Tests(unittest.TestCase):
    def test_exact_opening_gross_net_and_no_extra_primary(self):
        p, actions = fixture()
        row = normalize(p, actions, "w")
        self.assertTrue(row["valid"])
        self.assertEqual(row["pre_size_raw"], "0")
        self.assertEqual(row["source_pre_collateral_raw"], "0")
        self.assertEqual(row["source_post_collateral_raw"], "9639969")
        self.assertEqual(row["collateral_usd"], "9.639129329400223981896")
        self.assertEqual(row["gross_input_usd"], "9.99912896960584")
        raw = json.loads(row["raw_evidence_json"])
        self.assertEqual(raw["typed"]["gross_input_raw"], "10000000")
        self.assertEqual(raw["typed"]["executed_fees"]["positionFeeAmount"], "400034")
        self.assertEqual(raw["typed"]["executed_fees"]["traderDiscountAmount"], "40003")
        self.assertIsNone(row["tx_index"])
        self.assertIsNone(row["log_index"])
        self.assertEqual(p, fixture()[0])

    def test_missing_executed_warning_is_not_fatal(self):
        p, actions = fixture()
        row = normalize(p, actions[:1], "w")
        self.assertTrue(row["valid"])
        self.assertIn("missing_executed_metadata", row["warnings"])

    def test_wrong_join_is_fatal_and_never_supplies_liquidation(self):
        p, actions = fixture()
        actions[1]["account"] = "foreign"
        actions[1]["source_values_json"] = '{"orderType":"7"}'
        row = normalize(p, actions, "w")
        self.assertFalse(row["valid"])
        self.assertEqual(row["kind"], "increase")

    def test_signed_net_collateral_increase(self):
        p, _ = fixture()
        p.update(collateral_amount_raw="9", collateral_delta_raw="-2")
        row = normalize(p, [], "w")
        self.assertEqual(row["source_pre_collateral_raw"], "11")
        self.assertTrue(row["valid"])

    def test_partial_fraction_fields_and_close_zero_denominator(self):
        p, actions = fixture()
        p.update(event_name="decrease", source_size_usd_raw=str(600 * 10**30),
                 size_delta_usd_raw=str(400 * 10**30), collateral_amount_raw="6", collateral_delta_raw="4")
        row = normalize(p, [], "w")
        self.assertEqual(row["pre_size_raw"], str(1000 * 10**30))
        self.assertEqual(row["source_pre_collateral_raw"], "10")
        self.assertFalse(row["full_close"])
        p.update(source_size_usd_raw="0", collateral_amount_raw="0")
        row = normalize(p, [], "w")
        self.assertTrue(row["full_close"])
        self.assertIsNone(row["source_ratio"])

    def test_liquidation_distinct_from_context_and_bad_partial(self):
        p, actions = fixture()
        p.update(event_name="decrease", source_size_usd_raw="0", collateral_amount_raw="0")
        actions[1]["source_values_json"] = '{"orderType":"7"}'
        row = normalize(p, actions[1:], "w")
        self.assertEqual(row["kind"], "source_liquidation")
        self.assertTrue(row["valid"])
        p["source_size_usd_raw"] = "1"
        self.assertFalse(normalize(p, actions[1:], "w")["valid"])

    def test_zero_size_still_retained_context(self):
        p, _ = fixture()
        p["size_delta_usd_raw"] = "0"
        row = normalize(p, [], "w")
        self.assertEqual(row["kind"], "context")
        self.assertEqual(row["pre_size_raw"], row["post_size_raw"])

    def test_swap_or_unknown_token_cannot_claim_gross_input(self):
        p, actions = fixture()
        values = json.loads(actions[0]["source_values_json"])
        values["swapPath"] = '["0xswap"]'
        actions[0]["source_values_json"] = json.dumps(values)
        self.assertIsNone(normalize(p, actions, "w")["gross_input_usd"])
        p["collateral_token"] = "0xunknown"
        self.assertIsNone(normalize(p, actions, "w")["collateral_usd"])

    def test_no_float_or_boolean_or_negative_unsigned_units(self):
        for value in (True, 1.0, "1e30", "-1", "01", None):
            with self.assertRaises(ValueError):
                _integer(value)
        p, _ = fixture()
        p["source_size_usd_raw"] = "0"
        self.assertFalse(normalize(p, [], "w")["valid"])

    def test_duplicate_or_conflicting_actions_not_arbitrarily_selected(self):
        p, actions = fixture()
        row = normalize(p, actions + [copy.deepcopy(actions[1])], "w")
        self.assertFalse(row["valid"])
        p["value_versions"] = 2
        self.assertFalse(normalize(p, [], "w")["valid"])


class ExtractionTests(unittest.TestCase):
    def run_extract(self, duplicate_count=1, corrupt=False):
        import pyarrow as pa
        import pyarrow.parquet as pq
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "source"
            root.mkdir()
            token = root / "token.txt"
            token.write_bytes(b"pinned fixture metadata")
            p, actions = fixture()
            # Same prior block has two states: neither may be silently selected.
            previous = []
            for i in range(2):
                previous.append({**p, "source_identity": "prior" + str(i), "block_number": 392240000,
                    "timestamp_seconds": 1761045934, "source_size_usd_raw": str((i+1) * 10**30)})
            all_p = [{**p, "source_identity": p["source_identity"] + str(i)} for i in range(duplicate_count)] + previous
            entries = []
            for table, values in (("position_changes", all_p), ("trade_actions", actions)):
                path = root / (table + ".parquet")
                pq.write_table(pa.Table.from_pylist(values), path)
                entries.append(dict(path=path.name, protocol="v2", table=table, year="2025", month="10",
                                    sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            if corrupt:
                entries[0]["sha256"] = "0" * 64
            window = dict(id="w", account=p["account"], start_ms=1761091200000, end_ms=1761177600000)
            with patch.object(source_v2, "TOKEN_SOURCE", "token.txt"), patch.object(source_v2, "TOKEN_SOURCE_SHA", hashlib.sha256(token.read_bytes()).hexdigest()), patch.object(source_v2.shutil, "disk_usage", return_value=SimpleNamespace(total=2 * 10**12, free=10**12)):
                result = source_v2.extract(root, {"files": entries}, [window], Path(d) / "out")
                self.assertTrue((Path(d) / "out/v2/records.jsonl").is_file())
                return result

    def test_bounded_extraction_tied_prior_anchor_remains_unknown(self):
        r = self.run_extract()
        self.assertEqual(len(r["records"]), 1)
        self.assertEqual(len(r["anchors"]), 1)
        self.assertFalse(r["anchors"][0]["valid"])
        self.assertIsNone(r["anchors"][0]["size_raw"])
        self.assertEqual(r["anchors"][0]["status"], "ambiguous_latest_prior_block")
        self.assertEqual(len(json.loads(r["anchors"][0]["raw_evidence_json"])), 2)

    def test_tampered_manifest_input_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "manifest_input_integrity_failure"):
            self.run_extract(corrupt=True)

    def test_primary_limit_includes_all_changes_before_scenarios(self):
        with self.assertRaisesRegex(ValueError, "primary_action_limit_exceeded"):
            self.run_extract(duplicate_count=2001)


if __name__ == "__main__":
    unittest.main()
