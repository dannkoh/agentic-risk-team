"""Read completed ML815 one-minute feature exports without recalculating them.

``MarketFeatures(folder, feature_manifest_path=..., availability_delay_ms=...)``
authenticates a completed bundle, its ordered feature registry and its series
identity. ``latest`` and ``history`` return :class:`FeatureRead`: selected Arrow
rows, coverage information and source pins. History bounds refer to exclusive
candle-end timestamps: ``start_ms <= candle_end < end_ms``. Both methods exclude
rows whose nominal end plus the explicitly supplied delay exceeds observation
time. That delay is an assumption, not measured exchange publication latency.

Nulls and gaps remain visible. A stale latest row is returned with its actual
timestamp and a ``stale`` status, never relabelled as a current observation.
Only timestamp/symbol columns are scanned at construction; queries project the
requested features. The exported feature engine is neither imported nor copied.
"""
from __future__ import annotations

from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import sha


MINUTE_MS = 60_000
IDENTIFIERS = ("candle_end_utc", "symbol")


class FeatureBundleError(ValueError):
    """Missing, unfinished, inconsistent or changed feature input."""


@dataclass(frozen=True)
class FeatureRead:
    rows: pa.Table
    coverage: dict
    provenance: dict


def _integer(value, name, *, nonnegative=False):
    if type(value) is not int or (nonnegative and value < 0):
        requirement = "a nonnegative integer" if nonnegative else "an integer"
        raise ValueError(f"{name} must be {requirement} in milliseconds.")
    return value


def _signature(path):
    try:
        stat = path.stat()
    except OSError as error:
        raise FeatureBundleError(f"Required feature input is unavailable: {path}") from error
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FeatureBundleError(f"Cannot read feature metadata {path}: {error}") from error


class MarketFeatures:
    """A read-only, pinned ML815 export; no default availability delay is chosen."""

    def __init__(self, bundle_dir, *, feature_manifest_path, availability_delay_ms):
        self.availability_delay_ms = _integer(availability_delay_ms, "availability_delay_ms", nonnegative=True)
        self.root = Path(bundle_dir).expanduser().resolve()
        self._pins = {}
        self._series = {}
        if not self.root.is_dir():
            raise FeatureBundleError(
                f"Feature bundle does not exist: {self.root}. Supply the completed ML815 output directory; "
                "this reader does not build or download features."
            )
        summary_path = self.root / "summary.json"
        manifest_path = Path(feature_manifest_path).expanduser().resolve()
        columns_path = self.root / "feature_columns.json"
        self._pin(summary_path)
        summary = _json(summary_path)
        if not isinstance(summary, dict) or summary.get("status") != "complete":
            raise FeatureBundleError(f"Feature bundle is not complete: {summary_path}. Wait for status='complete'.")
        for path in (manifest_path, columns_path):
            self._pin(path)
        manifest = _json(manifest_path)
        try:
            names = [entry["name"] for entry in manifest["features"]]
        except (KeyError, TypeError) as error:
            raise FeatureBundleError(f"Invalid ordered feature registry: {manifest_path}") from error
        if (len(names) != 128 or not all(isinstance(name, str) and name for name in names)
                or len(set(names)) != 128 or set(names).intersection(IDENTIFIERS)
                or manifest.get("count") != 128):
            raise FeatureBundleError("The feature registry must declare exactly 128 distinct feature names.")
        if _json(columns_path) != names:
            raise FeatureBundleError("feature_columns.json does not match the supplied ordered 128-feature registry.")
        self.feature_names = tuple(names)
        self._schema = pa.schema([
            pa.field("candle_end_utc", pa.timestamp("ns", tz="UTC")), pa.field("symbol", pa.string()),
            *(pa.field(name, pa.float64()) for name in names),
        ])
        entries = summary.get("series")
        if (not isinstance(entries, list) or not entries or summary.get("feature_count") != 128
                or summary.get("series_count") != len(entries) or summary.get("processed_series") != len(entries)
                or summary.get("output_columns") != self._schema.names
                or summary.get("identifier_columns") != list(IDENTIFIERS)):
            raise FeatureBundleError("Completed summary has inconsistent series counts or output schema.")
        expected_files = []
        total_rows = 0
        for entry in entries:
            key = entry.get("key", {}) if isinstance(entry, dict) else {}
            if not isinstance(key, dict):
                raise FeatureBundleError("Each completed series must declare a series-identity mapping.")
            symbol = key.get("symbol")
            if (not isinstance(symbol, str) or not symbol or symbol in self._series
                    or {name: key.get(name) for name in ("exchange", "product", "interval", "price_family")}
                    != dict(exchange="binance", product="um", interval="1m", price_family="trade")):
                raise FeatureBundleError("Each symbol must identify one Binance USD-M (um), 1m, trade-price series.")
            files = entry.get("output_files")
            if (not isinstance(files, list) or len(files) != 1 or not isinstance(files[0], str)
                    or Path(files[0]).name != files[0] or not files[0].endswith(".parquet")):
                raise FeatureBundleError(f"Expected one local feature Parquet filename for {symbol}.")
            path = (self.root / files[0]).resolve()
            if path.parent != self.root or path.name in expected_files:
                raise FeatureBundleError("Feature output paths must be distinct files inside the bundle.")
            self._pin(path)
            index = self._validate_series(path, symbol, entry)
            self._series[symbol] = dict(path=path, key=dict(key), **index)
            expected_files.append(path.name)
            total_rows += index["rows"]
        if summary.get("output_files") != expected_files or summary.get("rows") != total_rows:
            raise FeatureBundleError("Completed summary output-file list or total row count does not match its files.")
        self._check_sources()
        self._generation_gap_policy = summary.get("gap_policy")

    def _pin(self, path):
        signature = _signature(path)
        try:
            digest = sha(path)
        except OSError as error:
            raise FeatureBundleError(f"Cannot authenticate feature input {path}: {error}") from error
        if signature != _signature(path):
            raise FeatureBundleError(f"Feature input changed while being authenticated: {path}")
        self._pins[path] = dict(path=str(path), bytes=signature[2], sha256=digest, signature=signature)

    def _check_sources(self):
        for path, pin in self._pins.items():
            if _signature(path) != pin["signature"]:
                raise FeatureBundleError(f"Pinned feature input changed: {path}. Open the completed bundle again.")

    def verify_sources(self):
        """Rehash all inputs explicitly; ordinary reads also check file identity/stat."""
        self._check_sources()
        for path, pin in self._pins.items():
            if sha(path) != pin["sha256"]:
                raise FeatureBundleError(f"Pinned feature input checksum changed: {path}")
        self._check_sources()
        return self.provenance

    @property
    def provenance(self):
        return dict(
            bundle_dir=str(self.root), availability_delay_ms=self.availability_delay_ms,
            availability_rule="nominal exclusive candle end + configured delay <= observation_time_ms",
            actual_publication_latency="unknown; configured delay is an assumption",
            generation_gap_policy=self._generation_gap_policy,
            validation_scope="file hashes, series identity, ordered schema, all timestamps and symbols; selected feature values on read",
            files=[{k: v for k, v in pin.items() if k != "signature"} for pin in self._pins.values()],
            series={symbol: deepcopy(entry["key"]) for symbol, entry in self._series.items()},
        )

    @property
    def symbols(self):
        return tuple(self._series)

    def _validate_series(self, path, symbol, entry):
        try:
            parquet = pq.ParquetFile(path)
        except (OSError, pa.ArrowException) as error:
            raise FeatureBundleError(f"Cannot open feature Parquet {path}: {error}") from error
        if not parquet.schema_arrow.equals(self._schema, check_metadata=False):
            raise FeatureBundleError(f"Wrong or reordered feature schema: {path}")
        groups, previous, first, rows, gap_count = [], None, None, 0, 0
        for group_number in range(parquet.num_row_groups):
            table = parquet.read_row_group(group_number, columns=list(IDENTIFIERS))
            if not table.num_rows:
                continue
            stamps, symbols = table.column(0), table.column(1)
            if stamps.null_count or symbols.null_count or not pc.all(pc.equal(symbols, symbol)).as_py():
                raise FeatureBundleError(f"Missing timestamps/symbols or mixed symbols in {path}")
            nanos = stamps.cast(pa.int64())
            minute_numbers = pc.divide_checked(nanos, MINUTE_MS * 1_000_000)
            if not pc.all(pc.equal(nanos, pc.multiply_checked(minute_numbers, MINUTE_MS * 1_000_000))).as_py():
                raise FeatureBundleError(f"Feature timestamps are not exclusive UTC minute boundaries: {path}")
            times = pc.divide_checked(nanos, 1_000_000)
            differences = pc.subtract_checked(times.slice(1), times.slice(0, len(times) - 1))
            group_first, group_last = times[0].as_py(), times[-1].as_py()
            if pc.any(pc.less_equal(differences, 0)).as_py() or (previous is not None and group_first <= previous):
                raise FeatureBundleError(f"Duplicate or nonmonotonic feature timestamps: {path}")
            gap_count += pc.sum(pc.not_equal(differences, MINUTE_MS).cast(pa.int64())).as_py() or 0
            if previous is not None and group_first - previous != MINUTE_MS:
                gap_count += 1
            first = group_first if first is None else first
            previous = group_last
            groups.append((group_first, previous, group_number))
            rows += table.num_rows
        if not rows or entry.get("rows") != rows or entry.get("gap_count") != gap_count:
            raise FeatureBundleError(f"Summary row/gap counts disagree with feature data: {path}")
        for name, value in (("first_candle_end_utc", first), ("last_candle_end_utc", previous)):
            try:
                declared = datetime.fromisoformat(entry[name].replace("Z", "+00:00"))
                matches = declared.tzinfo is not None and declared == datetime.fromtimestamp(value / 1000, timezone.utc)
            except (KeyError, TypeError, ValueError, AttributeError):
                matches = False
            if not matches:
                raise FeatureBundleError(f"Summary {name} disagrees with UTC data: {path}")
        return dict(groups=groups, starts=[group[0] for group in groups], rows=rows, first_ms=first, last_ms=previous)

    def _columns(self, columns):
        if columns is None:
            return list(self._schema.names)
        if isinstance(columns, (str, bytes)):
            raise ValueError("columns must be a sequence of column names, not a string.")
        selected = list(columns)
        if (not all(isinstance(name, str) for name in selected) or len(set(selected)) != len(selected)
                or any(name not in self._schema.names for name in selected)):
            raise ValueError("columns contains an unknown or duplicate feature/identifier name.")
        return [*IDENTIFIERS, *(name for name in selected if name not in IDENTIFIERS)]

    def _empty(self, columns):
        return pa.Table.from_batches([], schema=pa.schema([self._schema.field(name) for name in columns]))

    def _read(self, symbol, start_ms, end_ms, columns):
        series = self._series[symbol]
        groups = series["groups"]
        begin = max(0, bisect_right(series["starts"], start_ms) - 1)
        stop = bisect_right(series["starts"], end_ms - 1)
        selected = [group[2] for group in groups[begin:stop] if group[1] >= start_ms]
        if not selected:
            return self._empty(columns)
        table = pq.ParquetFile(series["path"]).read_row_groups(selected, columns=columns)
        times = pc.divide_checked(table["candle_end_utc"].cast(pa.int64()), 1_000_000)
        return table.filter(pc.and_(pc.greater_equal(times, start_ms), pc.less(times, end_ms)))

    def _result(self, rows, coverage):
        missing = {}
        for name in rows.column_names:
            if name in IDENTIFIERS:
                continue
            column = rows[name]
            if pc.any(pc.invert(pc.is_finite(column))).as_py():
                raise FeatureBundleError(f"Nonfinite observed feature value in {name}; null values must remain null.")
            missing[name] = column.null_count
        coverage["null_counts"] = missing
        self._check_sources()
        return FeatureRead(rows, coverage, self.provenance)

    def _context(self, symbol, observation_time_ms):
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("symbol must be a nonempty string.")
        observed = _integer(observation_time_ms, "observation_time_ms")
        self._check_sources()
        cutoff = observed - self.availability_delay_ms
        return dict(symbol=symbol, observation_time_ms=observed,
                    availability_delay_ms=self.availability_delay_ms,
                    latest_eligible_candle_end_ms=cutoff // MINUTE_MS * MINUTE_MS)

    def latest(self, symbol, *, observation_time_ms, columns=None):
        """Return at most one eligible row, with its true time, age and stale flag."""
        context = self._context(symbol, observation_time_ms)
        selected = self._columns(columns)
        expected = context["latest_eligible_candle_end_ms"]
        rows = self._empty(selected)
        if symbol not in self._series:
            return self._result(rows, dict(context, status="missing_symbol", reason="symbol_not_in_bundle"))
        series = self._series[symbol]
        index = bisect_right(series["starts"], expected) - 1
        if index >= 0:
            group = series["groups"][index]
            candidates = self._read(symbol, group[0], expected + 1, selected)
            if candidates.num_rows:
                rows = candidates.slice(candidates.num_rows - 1)
        if not rows.num_rows:
            return self._result(rows, dict(context, status="unavailable", reason="no_eligible_row",
                                           first_candle_end_ms=series["first_ms"]))
        actual = rows["candle_end_utc"].cast(pa.int64())[0].as_py() // 1_000_000
        return self._result(rows, dict(context, status="available" if actual == expected else "stale",
            candle_end_ms=actual, available_at_ms=actual + self.availability_delay_ms,
            age_ms=observation_time_ms - actual, missing_candles_since_row=(expected - actual) // MINUTE_MS))

    def history(self, symbol, *, start_ms, end_ms, observation_time_ms, columns=None):
        """Read the caller's candle-end interval, clipped to information available now."""
        start, end = _integer(start_ms, "start_ms"), _integer(end_ms, "end_ms")
        if end <= start:
            raise ValueError("history end_ms must be greater than start_ms.")
        context = self._context(symbol, observation_time_ms)
        selected = self._columns(columns)
        first_expected = -(-start // MINUTE_MS) * MINUTE_MS
        last_expected = min((end - 1) // MINUTE_MS * MINUTE_MS, context["latest_eligible_candle_end_ms"])
        expected_count = max(0, (last_expected - first_expected) // MINUTE_MS + 1)
        context.update(start_ms=start, end_ms=end, expected_eligible_rows=expected_count)
        rows = self._empty(selected)
        if symbol not in self._series:
            return self._result(rows, dict(context, status="missing_symbol", reason="symbol_not_in_bundle"))
        if expected_count:
            rows = self._read(symbol, first_expected, last_expected + 1, selected)
        times = pc.divide_checked(rows["candle_end_utc"].cast(pa.int64()), 1_000_000)
        gaps = []
        if expected_count:
            boundaries = pa.concat_arrays([pa.array([first_expected - MINUTE_MS], type=pa.int64()),
                                           times.combine_chunks(), pa.array([last_expected + MINUTE_MS], type=pa.int64())])
            differences = pc.subtract_checked(boundaries.slice(1), boundaries.slice(0, len(boundaries) - 1))
            for index in pc.indices_nonzero(pc.greater(differences, MINUTE_MS)).to_pylist():
                start_gap, end_gap = boundaries[index].as_py() + MINUTE_MS, boundaries[index + 1].as_py()
                gaps.append(dict(start_ms=start_gap, end_ms=end_gap, count=(end_gap - start_gap) // MINUTE_MS))
        status = ("available" if rows.num_rows == expected_count and expected_count else
                  "partial" if rows.num_rows else "unavailable" if expected_count else "no_eligible_candles")
        return self._result(rows, dict(context, status=status, returned_rows=rows.num_rows,
            missing_candles=expected_count - rows.num_rows, missing_candle_ranges=gaps,
            future_excluded=(end - 1) // MINUTE_MS * MINUTE_MS > context["latest_eligible_candle_end_ms"]))
