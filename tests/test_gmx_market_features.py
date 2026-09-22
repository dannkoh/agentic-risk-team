"""Feature-reader failure and timing fixtures; these are not historical data."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gmx_pilot.market_features import MarketFeatures, FeatureBundleError


FEATURES = [f"fixture_feature_{i}" for i in range(128)]


def iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat()


class MarketFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.bundle = self.root / "features"
        self.bundle.mkdir()
        self.registry = self.root / "registry.json"
        self.registry.write_text(json.dumps(dict(count=128, features=[dict(name=name) for name in FEATURES])))
        (self.bundle / "feature_columns.json").write_text(json.dumps(FEATURES))
        self.write_bundle()

    def write_bundle(self, times=(60_000, 120_000, 240_000), *, product="um", timezone_name="UTC", values=None):
        schema = pa.schema([
            pa.field("candle_end_utc", pa.timestamp("ns", tz=timezone_name)), pa.field("symbol", pa.string()),
            *(pa.field(name, pa.float64()) for name in FEATURES),
        ])
        rows = []
        for index, time in enumerate(times):
            row = dict(candle_end_utc=time * 1_000_000, symbol="BTCUSDT")
            row.update({name: float(index + 1) for name in FEATURES})
            row[FEATURES[0]] = (values or [None, 2.0, 3.0])[index % 3]
            rows.append(row)
        output = "BTCUSDT-features.parquet"
        pq.write_table(pa.Table.from_pylist(rows, schema=schema), self.bundle / output, row_group_size=2)
        entry = dict(key=dict(exchange="binance", product=product, symbol="BTCUSDT", interval="1m", price_family="trade"),
                     output_files=[output], rows=len(rows), gap_count=sum(b-a != 60_000 for a, b in zip(times, times[1:])),
                     first_candle_end_utc=iso(times[0]), last_candle_end_utc=iso(times[-1]))
        summary = dict(status="complete", feature_count=128, series_count=1, processed_series=1,
                       rows=len(rows), series=[entry], output_files=[output], gap_policy="reset",
                       output_columns=schema.names, identifier_columns=["candle_end_utc", "symbol"])
        self.write_summary(summary)

    def write_summary(self, value):
        (self.bundle / "summary.json").write_text(json.dumps(value))

    def summary(self):
        return json.loads((self.bundle / "summary.json").read_text())

    def reader(self, delay=0):
        return MarketFeatures(self.bundle, feature_manifest_path=self.registry, availability_delay_ms=delay)

    def test_delay_is_required_nonnegative_integer(self):
        with self.assertRaises(TypeError):
            MarketFeatures(self.bundle, feature_manifest_path=self.registry)
        for delay in (-1, 0.5, True, "0"):
            with self.subTest(delay=delay), self.assertRaises(ValueError):
                self.reader(delay)

    def test_future_exclusion_and_exact_declared_availability(self):
        reader = self.reader(1_000)
        prior = reader.latest("BTCUSDT", observation_time_ms=120_999, columns=[FEATURES[1]])
        current = reader.latest("BTCUSDT", observation_time_ms=121_000, columns=[FEATURES[1]])
        self.assertEqual(prior.coverage["candle_end_ms"], 60_000)
        self.assertEqual(current.coverage["candle_end_ms"], 120_000)
        self.assertEqual(current.coverage["available_at_ms"], 121_000)
        self.assertEqual(current.rows[FEATURES[1]][0].as_py(), 2.0)
        self.assertEqual(prior.coverage["status"], "available")
        self.assertEqual(reader.latest("BTCUSDT", observation_time_ms=60_999).rows.num_rows, 0)

    def test_history_clips_to_observation_without_future_values(self):
        result = self.reader(1_000).history("BTCUSDT", start_ms=60_000, end_ms=300_000,
                                           observation_time_ms=120_999, columns=[FEATURES[1]])
        self.assertEqual(result.rows.num_rows, 1)
        self.assertTrue(result.coverage["future_excluded"])
        self.assertEqual(result.coverage["expected_eligible_rows"], 1)
        self.assertEqual(result.coverage["status"], "available")

    def test_gap_null_and_stale_rows_are_not_filled(self):
        reader = self.reader()
        latest = reader.latest("BTCUSDT", observation_time_ms=180_000, columns=[FEATURES[0]])
        self.assertEqual(latest.coverage["status"], "stale")
        self.assertEqual(latest.coverage["candle_end_ms"], 120_000)
        self.assertEqual(latest.coverage["missing_candles_since_row"], 1)
        result = reader.history("BTCUSDT", start_ms=60_000, end_ms=300_000,
                                observation_time_ms=300_000, columns=[FEATURES[0]])
        self.assertEqual(result.coverage["status"], "partial")
        self.assertEqual(result.coverage["null_counts"], {FEATURES[0]: 1})
        self.assertIsNone(result.rows[FEATURES[0]][0].as_py())
        self.assertEqual(result.coverage["missing_candle_ranges"], [dict(start_ms=180_000, end_ms=240_000, count=1)])
        self.assertFalse(result.coverage["future_excluded"])

    def test_empty_future_unknown_symbol_and_outside_coverage(self):
        reader = self.reader()
        unknown = reader.latest("ETHUSDT", observation_time_ms=120_000)
        self.assertEqual(unknown.coverage["status"], "missing_symbol")
        self.assertEqual(unknown.rows.num_rows, 0)
        before = reader.history("BTCUSDT", start_ms=-60_000, end_ms=60_000, observation_time_ms=120_000)
        self.assertEqual(before.coverage["status"], "unavailable")
        self.assertEqual(before.coverage["missing_candles"], 2)
        future = reader.history("BTCUSDT", start_ms=300_000, end_ms=360_000, observation_time_ms=240_000)
        self.assertEqual(future.coverage["status"], "no_eligible_candles")
        self.assertEqual(future.rows.num_rows, 0)
        after = reader.latest("BTCUSDT", observation_time_ms=600_000)
        self.assertEqual(after.coverage["status"], "stale")
        self.assertEqual(after.coverage["candle_end_ms"], 240_000)

    def test_projection_and_invalid_queries(self):
        reader = self.reader()
        result = reader.latest("BTCUSDT", observation_time_ms=120_000,
                               columns=[FEATURES[2], "symbol", FEATURES[0]])
        self.assertEqual(result.rows.column_names, ["candle_end_utc", "symbol", FEATURES[2], FEATURES[0]])
        for columns in (["missing"], [FEATURES[0], FEATURES[0]], FEATURES[0], [None]):
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                reader.latest("BTCUSDT", observation_time_ms=120_000, columns=columns)
        with self.assertRaises(ValueError):
            reader.history("BTCUSDT", start_ms=0, end_ms=0, observation_time_ms=120_000)
        with self.assertRaises(ValueError):
            reader.latest("BTCUSDT", observation_time_ms=True)

    def test_history_bounds_across_row_groups_and_nonboundary_queries(self):
        self.write_bundle(times=(60_000, 120_000, 180_000, 240_000, 300_000))
        result = self.reader().history("BTCUSDT", start_ms=60_001, end_ms=300_000,
                                        observation_time_ms=300_000, columns=[])
        self.assertEqual(result.rows["candle_end_utc"].cast(pa.int64()).to_pylist(),
                         [value * 1_000_000 for value in (120_000, 180_000, 240_000)])
        self.assertEqual(result.coverage["status"], "available")
        self.assertEqual(result.coverage["expected_eligible_rows"], 3)
        self.assertEqual(result.coverage["null_counts"], {})

    def test_missing_and_unfinished_bundles(self):
        with self.assertRaisesRegex(FeatureBundleError, "does not exist"):
            MarketFeatures(self.root / "absent", feature_manifest_path=self.registry, availability_delay_ms=0)
        summary = self.summary()
        summary["status"] = "running"
        self.write_summary(summary)
        with self.assertRaisesRegex(FeatureBundleError, "not complete"):
            self.reader()
        summary["status"] = "complete"
        self.write_summary(summary)
        (self.bundle / "BTCUSDT-features.parquet").unlink()
        with self.assertRaisesRegex(FeatureBundleError, "unavailable"):
            self.reader()

    def test_wrong_product_and_series_identity(self):
        for field, value in (("product", "spot"), ("price_family", "mark"), ("interval", "5m"), ("exchange", "other")):
            self.write_bundle()
            summary = self.summary()
            summary["series"][0]["key"][field] = value
            self.write_summary(summary)
            with self.subTest(field=field), self.assertRaisesRegex(FeatureBundleError, "USD-M"):
                self.reader()

    def test_duplicates_and_decreasing_times_in_or_across_row_groups(self):
        for times in ((60_000, 60_000, 120_000), (60_000, 120_000, 120_000), (120_000, 60_000, 240_000)):
            self.write_bundle(times)
            with self.subTest(times=times), self.assertRaisesRegex(FeatureBundleError, "Duplicate or nonmonotonic"):
                self.reader()

    def test_utc_minute_boundaries_are_required(self):
        self.write_bundle((60_001, 120_001, 240_001))
        with self.assertRaisesRegex(FeatureBundleError, "minute boundaries"):
            self.reader()
        self.write_bundle(timezone_name=None)
        with self.assertRaisesRegex(FeatureBundleError, "schema"):
            self.reader()

    def test_ordered_manifest_and_parquet_schema(self):
        reordered = [FEATURES[1], FEATURES[0], *FEATURES[2:]]
        (self.bundle / "feature_columns.json").write_text(json.dumps(reordered))
        with self.assertRaisesRegex(FeatureBundleError, "ordered 128-feature registry"):
            self.reader()
        (self.bundle / "feature_columns.json").write_text(json.dumps(FEATURES))
        path = self.bundle / "BTCUSDT-features.parquet"
        table = pq.read_table(path)
        pq.write_table(table.select(["candle_end_utc", "symbol", *reordered]), path)
        with self.assertRaisesRegex(FeatureBundleError, "schema"):
            self.reader()

    def test_summary_counts_and_symbol_mismatch(self):
        summary = self.summary()
        summary["series"][0]["gap_count"] = 0
        self.write_summary(summary)
        with self.assertRaisesRegex(FeatureBundleError, "row/gap"):
            self.reader()
        self.write_bundle()
        path = self.bundle / "BTCUSDT-features.parquet"
        table = pq.read_table(path)
        table = table.set_column(1, "symbol", pa.array(["BTCUSDT", "ETHUSDT", "BTCUSDT"]))
        pq.write_table(table, path)
        with self.assertRaisesRegex(FeatureBundleError, "mixed symbols"):
            self.reader()

    def test_file_escape_is_rejected(self):
        summary = self.summary()
        summary["series"][0]["output_files"] = ["../escaped.parquet"]
        self.write_summary(summary)
        with self.assertRaisesRegex(FeatureBundleError, "local feature Parquet"):
            self.reader()

    def test_source_pins_and_changed_inputs(self):
        reader = self.reader()
        provenance = reader.verify_sources()
        self.assertEqual(len(provenance["files"]), 4)
        self.assertTrue(all(len(item["sha256"]) == 64 for item in provenance["files"]))
        self.assertEqual(provenance["generation_gap_policy"], "reset")
        self.assertIn(str(self.registry.resolve()), {item["path"] for item in provenance["files"]})
        result = reader.latest("BTCUSDT", observation_time_ms=120_000)
        result.provenance["series"]["BTCUSDT"]["product"] = "spot"
        self.assertEqual(reader.provenance["series"]["BTCUSDT"]["product"], "um")
        path = self.bundle / "summary.json"
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(FeatureBundleError, "changed"):
            reader.latest("BTCUSDT", observation_time_ms=120_000)

    def test_nonfinite_values_are_rejected_when_read(self):
        self.write_bundle(values=[None, float("inf"), 3.0])
        reader = self.reader()
        reader.latest("BTCUSDT", observation_time_ms=60_000, columns=[FEATURES[0]])
        with self.assertRaisesRegex(FeatureBundleError, "Nonfinite"):
            reader.latest("BTCUSDT", observation_time_ms=120_000, columns=[FEATURES[0]])


if __name__ == "__main__":
    unittest.main()
