"""Tentative, source-qualified V2 reconstruction from committed local collection.

Import has no writes or network calls. The caller supplies its guarded Store and
holds the destination lock before invoking prepare_acquired(store, tasks).
V1 reconstruction stays in gmx_local_v1_prepare: V1 logs are not V2 state events.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from bisect import bisect_left
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
import shutil


FIELDS = {
    "source_identity": ("source_identity", "source_id"),
    "source_entity_id": ("source_entity_id", "id"),
    "account": ("account_canonical", "account"), "position_key": ("position_key", "positionKey"),
    "order_key": ("order_key", "orderKey"), "market": ("market_canonical", "market"),
    "collateral_token": ("collateralToken",), "is_long": ("isLong",),
    "change_type": ("type",), "size_usd_raw": ("sizeInUsd",),
    "size_tokens_raw": ("sizeInTokens",), "size_delta_usd_raw": ("sizeDeltaUsd",),
    "collateral_amount_raw": ("collateralAmount",), "block": ("block", "source_block_number"),
    "timestamp": ("timestamp", "source_timestamp_seconds"),
    "native_transaction_index": ("native_transaction_index", "transaction_index"),
    "reference_lifecycle_id": ("inferred_lifecycle_id",),
    "source_ref": ("source_ref", "provenance_path"), "source_task_id": ("source_task_id",),
}
RAW_SIZE_FIELDS = ("size_usd_raw", "size_tokens_raw", "size_delta_usd_raw", "collateral_amount_raw")


def spill_cap_bytes(config, volume, dataset_bytes):
    """Bound one DuckDB session by current free space and total data allowance."""
    setting = "duckdb_prepare_max_temp_bytes"
    configured = config.get(setting, 10 * 1024**3)
    if type(configured) is not int or configured <= 0:
        raise ValueError(setting + " must be a positive integer number of bytes")
    reserve = max(config["minimum_free_bytes"], int(volume.total * config["reserve_disk_fraction"]))
    output_headroom = 256 * 1024 * 1024
    available = min(volume.free - reserve, config["maximum_dataset_bytes"] - dataset_bytes) - output_headroom
    if available <= 0:
        raise RuntimeError("Insufficient space for DuckDB spill while preserving disk reserve, "
                           "dataset allowance and 256 MiB output headroom")
    return min(configured, available)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def read_json(path, default=None):
    return json.loads(Path(path).read_text()) if Path(path).exists() else default


def epoch(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def merged(intervals):
    result = []
    for lo, hi in sorted(intervals):
        if result and lo <= result[-1][1]:
            result[-1] = (result[-1][0], max(hi, result[-1][1]))
        else:
            result.append((lo, hi))
    return result


def covers(intervals, lo, hi):
    return any(begin <= lo and finish >= hi for begin, finish in intervals)


class Coverage:
    """Completed source queries support gaps only for their actual filters."""
    def __init__(self, store, tasks, reference_rows):
        from gmx_local_v2 import FIRST_ACTIVITY_DAY
        self.source_start = epoch(store.config.get("v2_indexed_activity_start_utc", FIRST_ACTIVITY_DAY))
        self.complete = []
        self.reference_accounts = {}
        for row in reference_rows:
            account = row["account"].lower()
            self.reference_accounts[account] = max(self.reference_accounts.get(account, 0), row["timestamp"] + 1)
        for task in tasks:
            if task.get("protocol") != "v2" or task.get("entity") != "positionChanges":
                continue
            cp = read_json(store.root / store.checkpoint_path(task), {})
            if cp.get("status") == "complete" and cp.get("complete_indexed_extraction") and task.get("start") is not None:
                self.complete.append(task)
        self.cache = {}

    def intervals(self, account, market=None):
        key = (account.lower(), market.lower() if market else None)
        if key in self.cache:
            return self.cache[key]
        result = []
        if key[0] in self.reference_accounts:
            result.append((self.source_start, self.reference_accounts[key[0]]))
        for task in self.complete:
            where = task.get("where", {})
            accounts = where.get("account_in", [where["account_eq"]] if where.get("account_eq") else None)
            if accounts is not None and key[0] not in {a.lower() for a in accounts}:
                continue
            included = where.get("market_in", [where["market_eq"]] if where.get("market_eq") else None)
            excluded = task.get("excluded_previously_collected_markets", where.get("market_not_in", []))
            if market is None:
                # Only an explicitly account-filtered, all-market recovery query
                # supports a complete account portfolio. BTC/ETH inventory does not.
                if not accounts or included or excluded or not task.get("scope", "").startswith("cohort_full_history_"):
                    continue
            else:
                if included is not None and key[1] not in {m.lower() for m in included}:
                    continue
                if key[1] in {m.lower() for m in excluded}:
                    continue
            result.append((task["start"], task["end"]))
        self.cache[key] = merged(result)
        return self.cache[key]

    def gap(self, row, start, end):
        return covers(self.intervals(row["account"], row["market"]), start, end)

    def account_from_inception(self, account, end):
        return covers(self.intervals(account), self.source_start, end)


def committed_files(store, tasks):
    groups = defaultdict(set)
    provenance = []
    for task in tasks:
        cp = read_json(store.root / store.checkpoint_path(task), {})
        for page in cp.get("pages", []):
            parts = page.get("parquet_parts") or ([{"path": page["parquet_ref"], "rows": page["rows"],
                                                   "sha256": page.get("parquet_sha256")}]
                                                   if page.get("parquet_ref") else [])
            for part in parts:
                groups[(task["protocol"], task["entity"])].add(str(store.root / part["path"]))
                provenance.append({"task_id": task["id"], "path": part["path"], "sha256": part.get("sha256"),
                                   "rows": part["rows"], "query_status": cp.get("status")})
    return groups, sorted(provenance, key=lambda row: (row["path"], row["task_id"]))


def projection(connection, paths, origin):
    source = "read_parquet([" + ",".join(literal(path) for path in sorted(paths)) + "],union_by_name=true,hive_partitioning=false)"
    fields = {row[0] for row in connection.execute("DESCRIBE SELECT * FROM " + source).fetchall()}
    selections = []
    for output, choices in FIELDS.items():
        cast = "BIGINT" if output in ("block", "timestamp", "native_transaction_index") else "BOOLEAN" if output == "is_long" else "VARCHAR"
        values = [f'TRY_CAST("{field}" AS {cast})' for field in choices if field in fields]
        expr = "coalesce(" + ",".join(values + ["NULL"]) + ")" if values else f"CAST(NULL AS {cast})"
        if output == "source_identity":
            expr = "regexp_replace(" + expr + ",'^(squid|graph|rpc_logs):','')"
        if output in ("account", "market", "collateral_token"):
            expr = "lower(" + expr + ")"
        selections.append(expr + " AS " + output)
    selections.extend([literal(origin) + " origin", ("0" if origin == "reference" else "1") + " origin_priority"])
    return "SELECT " + ",".join(selections) + " FROM " + source


class Writer:
    """Bounded buffers and immutable generation parts; manifest is committed last."""
    def __init__(self, store, generation):
        self.store, self.generation = store, generation
        self.buffers = defaultdict(list)
        self.parts = defaultdict(list)
        self.counts = Counter()

    def emit(self, name, row):
        self.buffers[name].append(row)
        self.counts[name] += 1
        if len(self.buffers[name]) >= 20000:
            self.flush(name)

    def flush(self, name):
        import pyarrow as pa
        import pyarrow.parquet as pq
        rows = self.buffers[name]
        if not rows:
            return
        path = f"derived/acquired_v2/generation={self.generation}/{name}/part-{len(self.parts[name]):06d}.parquet"
        columns = sorted({key for row in rows for key in row})
        arrays = {}
        for key in columns:
            values = [row.get(key) for row in rows]
            arrays[key] = pa.array(values, type=pa.string() if not any(value is not None for value in values) else None)
        buffer = pa.BufferOutputStream()
        pq.write_table(pa.table(arrays), buffer, compression="zstd")
        body = buffer.getvalue().to_pybytes()
        self.store.write_bytes(path, body, immutable=True)
        self.parts[name].append({"path": path, "rows": len(rows), "sha256": digest(body), "bytes": len(body)})
        rows.clear()

    def finish(self):
        for name in list(self.buffers):
            self.flush(name)
        return dict(self.parts)


def ordered_groups(rows):
    """No source ID ordering is used to resolve any native event tie."""
    for block, group in itertools.groupby(rows, key=lambda row: row["block"]):
        group = list(group)
        if len(group) == 1:
            yield group, True
        else:
            indices = [row["native_transaction_index"] for row in group]
            supported = None not in indices and len(indices) == len(set(indices))
            # Unsupported ties are serialized deterministically only. The
            # consumer marks every row unresolved and never applies this order.
            yield (sorted(group, key=lambda row: row["native_transaction_index"]) if supported else
                   sorted(group, key=lambda row: row["source_identity"])), supported


def process_position(rows, coverage, writer):
    """Split fragments on unresolved order, missing intervals, or inconsistent size.

    A first increase with size==delta in a sampled day is only an apparent
    opening. A full indexed inception query, audited opening, or covered prior
    zero state is required before it becomes an anchored opening.
    """
    segments, mapped = [], {}
    current, prior = None, None

    def finish(reason, boundary_timestamp=None):
        nonlocal current
        if current is None:
            return
        current["fragment_end_reason"] = reason
        current["terminal_zero_observed"] = current["last_size_usd_raw"] == "0"
        support_end = next((end for start, end in coverage.intervals(current["account"], current["market"])
                            if start <= current["last_timestamp"] < end), current["last_timestamp"])
        if boundary_timestamp is not None:
            support_end = min(support_end, boundary_timestamp)
        current["state_followup_observed_until_exclusive"] = support_end
        current["observed_or_censored"] = "observed_zero_size_terminal" if current["terminal_zero_observed"] else "censored_fragment"
        current["adequate_lifecycle_outcome_followup"] = (current["opening_anchored"] and current["terminal_zero_observed"]
                                                         and current["all_internal_intervals_covered"])
        current["liquidation_label"] = None
        current["full_experiment_ready"] = False
        segments.append(current)
        writer.emit("tentative_lifecycles", current)
        if not current["terminal_zero_observed"] and support_end > current["last_timestamp"]:
            writer.emit("position_holding_intervals", {
                "fragment_id": current["fragment_id"], "protocol_version": "v2",
                "account": current["account"], "position_key": current["position_key"],
                "start": current["last_timestamp"], "end": support_end,
                "start_block": current["last_block"], "end_block": None,
                "state_source_identity": current["last_source_identity"], "next_event_source_identity": None,
                "size_usd_raw": current["last_size_usd_raw"],
                "collateral_amount_raw": current["last_collateral_amount_raw"],
                "complete_indexed_interval": True, "relative_event_order_supported": True,
                "native_log_order_verified": False, "price_path_supported": False, "rule_cost_path_supported": False,
                "censored_at_fragment_end": True,
                "semantics": "source-observed state after last action through completed indexed boundary; future outcome censored"})
        current = None

    for group, order_supported in ordered_groups(rows):
        if not order_supported:
            finish("censored_at_unresolved_same_position_block_tie", min(row["timestamp"] for row in group))
            prior = None
            for row in group:
                writer.emit("position_state_observations", state_row(row, None, False, None, None, False))
                mapped[row["source_identity"]] = None
            continue
        for row in group:
            after, delta = int(row["size_usd_raw"]), int(row["size_delta_usd_raw"])
            sign = 1 if row["change_type"] == "increase" else -1 if row["change_type"] == "decrease" else None
            implied_before = after - sign * delta if sign is not None else None
            if sign is None or min(after, delta) < 0 or implied_before < 0 or row["source_conflict"]:
                finish("censored_at_invalid_or_conflicting_source_state", row["timestamp"])
                writer.emit("position_state_observations", state_row(row, None, True, None, None, False))
                mapped[row["source_identity"]] = None
                prior = None
                continue
            covered = bool(prior and coverage.gap(row, prior["timestamp"], row["timestamp"] + 1))
            residual = after - (int(prior["size_usd_raw"]) + sign * delta) if prior else None
            if prior and (not covered or residual != 0):
                finish("censored_at_uncollected_interval" if not covered else "censored_at_size_transition_mismatch", row["timestamp"])
            reference_opening = bool(row.get("reference_lifecycle_id") and
                                     row["reference_lifecycle_id"].endswith(":" + row["order_key"]))
            inception = coverage.account_from_inception(row["account"], row["timestamp"] + 1)
            anchored = bool(after > 0 and implied_before == 0 and
                            (reference_opening or prior and covered and residual == 0 and prior["size_usd_raw"] == "0"
                             or prior is None and inception))
            if prior and current and prior["size_usd_raw"] != "0":
                writer.emit("position_holding_intervals", {
                    "fragment_id": current["fragment_id"], "protocol_version": "v2",
                    "account": row["account"], "position_key": row["position_key"],
                    "start": prior["timestamp"], "end": row["timestamp"],
                    "start_block": prior["block"], "end_block": row["block"],
                    "state_source_identity": prior["source_identity"], "next_event_source_identity": row["source_identity"],
                    "size_usd_raw": prior["size_usd_raw"], "collateral_amount_raw": prior["collateral_amount_raw"],
                    "complete_indexed_interval": covered, "relative_event_order_supported": True,
                    "native_log_order_verified": False, "price_path_supported": False, "rule_cost_path_supported": False,
                    "censored_at_fragment_end": False,
                    "semantics": "observed size held after start event until before next event only where indexed interval is complete"})
            if current is None:
                current = {"fragment_id": "42161:v2:fragment:" + row["position_key"] + ":" + row["source_entity_id"],
                           "protocol_version": "v2", "account": row["account"], "market": row["market"],
                           "position_key": row["position_key"], "collateral_token": row["collateral_token"],
                           "is_long": row["is_long"], "first_timestamp": row["timestamp"], "first_block": row["block"],
                           "first_source_identity": row["source_identity"], "opening_anchored": anchored,
                           "apparent_opening_from_local_delta": implied_before == 0 and after > 0,
                           "carry_in_state_unresolved": not anchored,
                           "opening_basis": "verified reference opening" if reference_opening else "covered observed prior zero or full indexed inception" if anchored else "fragment starts inside partial collection; not assumed flat",
                           "all_internal_intervals_covered": True, "source_event_count": 0,
                           "native_log_order_verified": False, "all_rows_have_reference_evidence": True}
            current.update(last_timestamp=row["timestamp"], last_block=row["block"],
                           last_source_identity=row["source_identity"], last_size_usd_raw=row["size_usd_raw"],
                           last_collateral_amount_raw=row["collateral_amount_raw"])
            current["source_event_count"] += 1
            current["all_rows_have_reference_evidence"] &= row["has_reference"]
            mapped[row["source_identity"]] = current["fragment_id"]
            writer.emit("position_state_observations", state_row(row, current["fragment_id"], True,
                                                                 str(implied_before), None if residual is None else str(residual), covered))
            if after == 0:
                finish("observed_zero_size_terminal")
            prior = row
    finish("censored_at_last_collected_event")
    return segments, mapped


def state_row(row, fragment_id, relative_order, implied_before, residual, covered):
    return {**{field: row.get(field) for field in FIELDS if field not in ("source_task_id", "source_ref")},
            "protocol_version": "v2", "fragment_id": fragment_id,
            "has_acquisition": row["has_acquisition"], "has_reference": row["has_reference"],
            "provenance_references_json": row["provenance_references_json"],
            "source_conflict": row["source_conflict"], "relative_event_order_supported": relative_order,
            "native_log_order_verified": False,
            "implied_before_size_usd_raw": implied_before,
            "previous_observation_size_residual_raw": residual,
            "preceding_indexed_interval_complete": covered,
            "post_size_and_collateral_are_source_observations": True,
            "collateral_cashflow_reconciled": False,
            "account_equity_verified": False}


def stream_rows(connection, sql, batch=10000):
    cursor = connection.execute(sql)
    keys = [field[0] for field in cursor.description]
    while rows := cursor.fetchmany(batch):
        for row in rows:
            yield dict(zip(keys, row))


def order_view(connection, groups, reference_root):
    paths = groups.get(("v2", "tradeActions"), set())
    reference = reference_root / "tables/reference_evidence/orders.parquet"
    sources = [(paths, False)] if paths else []
    if reference.exists():
        sources.append(({str(reference)}, True))
    queries = []
    wanted = {"id": "VARCHAR", "orderKey": "VARCHAR", "eventName": "VARCHAR", "timestamp": "BIGINT",
              "account": "VARCHAR", "marketAddress": "VARCHAR", "positionKey": "VARCHAR",
              "sizeDeltaUsd": "VARCHAR", "initialCollateralDeltaAmount": "VARCHAR", "initialCollateralTokenAddress": "VARCHAR",
              "isLong": "BOOLEAN", "orderType": "VARCHAR", "triggerPrice": "VARCHAR", "acceptablePrice": "VARCHAR"}
    for files, is_reference in sources:
        source = "read_parquet([" + ",".join(literal(path) for path in sorted(files)) + "],union_by_name=true,hive_partitioning=false)"
        fields = {row[0] for row in connection.execute("DESCRIBE SELECT * FROM " + source).fetchall()}
        expressions = [(f'TRY_CAST("{name}" AS {dtype})' if name in fields else f'CAST(NULL AS {dtype})') + ' AS "' + name + '"'
                       for name, dtype in wanted.items()]
        if not is_reference and "source_entity" in fields:
            source += " WHERE source_entity='tradeActions'"
        queries.append("SELECT " + ",".join(expressions) + " FROM " + source)
    if queries:
        connection.execute("CREATE TEMP TABLE action_source_rows AS " + " UNION ALL ".join(queries))
        conflict = " OR ".join(f'count(DISTINCT "{field}")>1' for field in wanted if field != "id")
        columns = [f'first("{field}" ORDER BY "{field}") FILTER(WHERE "{field}" IS NOT NULL) "{field}"' for field in wanted if field != "id"]
        connection.execute("CREATE TEMP TABLE action_rows AS SELECT id," + ",".join(columns) + ",(" + conflict + ") action_conflict FROM action_source_rows GROUP BY id")
    else:
        connection.execute("CREATE TEMP TABLE action_rows AS SELECT " + ",".join(f'CAST(NULL AS {dtype}) "{name}"' for name, dtype in wanted.items()) + ",false action_conflict WHERE false")
    return list(wanted)


def prepare_acquired(store, tasks):
    """Write a new immutable derived generation only when explicitly invoked."""
    import duckdb
    import pyarrow.parquet as pq
    from gmx_local_store import disk_usage

    store.guard(32 * 1024 * 1024)
    spill_config = dict(store.config)
    original_allowance = getattr(store, "allowance", None)
    if original_allowance is not None:
        spill_config["maximum_dataset_bytes"] = min(spill_config["maximum_dataset_bytes"], original_allowance)
    spill_limit = spill_cap_bytes(spill_config, shutil.disk_usage(store.root), disk_usage(store.root)[0])
    groups, provenance = committed_files(store, tasks)
    reference_manifest = read_json(store.root / "manifests/reference-preparation.json", {})
    reference_file = store.root / "tables/reference_evidence/position_events.parquet"
    reference_ready = reference_manifest.get("status") == "complete_selected_reference_slice" and reference_file.exists()
    reference_rows = pq.read_table(reference_file, columns=["account", "timestamp"]).to_pylist() if reference_ready else []
    coverage = Coverage(store, tasks, reference_rows)
    fingerprint = {"committed_source_parts": provenance,
                   "reference_manifest_sha256": digest((store.root / "manifests/reference-preparation.json").read_bytes()) if reference_ready else None,
                   "implementation_sha256": digest(Path(__file__).read_bytes()),
                   "completed_query_coverage": [{"id": task["id"], "start": task["start"], "end": task["end"], "where": task.get("where")}
                                                for task in coverage.complete]}
    generation = digest(canonical(fingerprint).encode())[:24]
    writer = Writer(store, generation)
    connection = duckdb.connect()
    # Keep output admission below the allowance even before Store remeasures spill.
    if original_allowance is not None:
        store.allowance = original_allowance - spill_limit
    try:
        connection.execute("SET memory_limit=" + literal(store.config.get("duckdb_memory_limit", "4GB")))
        (store.root / "work/duckdb-acquired").mkdir(parents=True, exist_ok=True)
        connection.execute("SET temp_directory=" + literal(store.root / "work/duckdb-acquired"))
        connection.execute("SET max_temp_directory_size=" + literal(str(spill_limit) + "B"))
        selects = []
        if groups.get(("v2", "positionChanges")):
            selects.append(projection(connection, groups[("v2", "positionChanges")], "acquisition"))
        if reference_ready:
            selects.append(projection(connection, {str(reference_file)}, "reference"))
        if not selects:
            result = {"status": "no_committed_v2_positions", "generation": generation, "files": {},
                      "full_population_complete": False, "source_parts": provenance}
            store.save("manifests/acquired-preparation.json", result)
            return result
        connection.execute("CREATE TEMP TABLE position_source_rows AS " + " UNION ALL ".join(selects))
        nonidentity = [field for field in FIELDS if field != "source_identity"]
        conflict_fields = [field for field in nonidentity if field not in ("source_ref", "source_task_id", "native_transaction_index", "reference_lifecycle_id")]
        aggregates = [f'first("{field}" ORDER BY origin_priority,source_ref) FILTER(WHERE "{field}" IS NOT NULL) AS "{field}"' for field in nonidentity]
        aggregates.extend(["bool_or(origin='reference') has_reference", "bool_or(origin='acquisition') has_acquisition",
                           "to_json(list_sort(list(DISTINCT concat(origin,':',source_ref)))) provenance_references_json",
                           "(" + " OR ".join(f'count(DISTINCT "{field}")>1' for field in conflict_fields) + ") source_conflict"])
        connection.execute("CREATE TEMP TABLE positions AS SELECT source_identity," + ",".join(aggregates) + " FROM position_source_rows GROUP BY source_identity")
        totals = dict(zip(["source_rows_with_overlap", "unique_positions", "acquired_positions", "reference_positions", "overlap_positions", "conflicting_positions"],
                          connection.execute("SELECT (SELECT count(*) FROM position_source_rows),count(*),count(*) FILTER(WHERE has_acquisition),count(*) FILTER(WHERE has_reference),count(*) FILTER(WHERE has_acquisition AND has_reference),count(*) FILTER(WHERE source_conflict) FROM positions").fetchone()))
        invalid = connection.execute("SELECT count(*) FROM positions WHERE account IS NULL OR position_key IS NULL OR market IS NULL OR block IS NULL OR timestamp IS NULL OR size_usd_raw IS NULL OR size_delta_usd_raw IS NULL").fetchone()[0]
        totals["invalid_required_field_positions"] = invalid
        if invalid:
            raise ValueError("Required V2 state fields are absent; preserve sources and resolve before derived reconstruction")
        request_fields = order_view(connection, groups, store.root if reference_ready else Path("/nonexistent"))
        request_columns = [f'first("{field}" ORDER BY timestamp,id) FILTER(WHERE "eventName"=\'OrderCreated\') AS "request__{field}"'
                           for field in request_fields]
        connection.execute('CREATE TEMP TABLE request_metadata AS SELECT "orderKey" order_key,' + ",".join(request_columns) +
                           ',count(*) FILTER(WHERE "eventName"=\'OrderCreated\') request_count,'
                           'count(*) FILTER(WHERE "eventName"=\'OrderUpdated\') observed_update_count,'
                           'bool_or(action_conflict) order_action_conflict FROM action_rows GROUP BY "orderKey"')
        connection.execute("CREATE TEMP TABLE order_part_counts AS SELECT order_key,count(*) order_execution_parts FROM positions GROUP BY order_key")
        totals["deduplicated_order_action_rows"] = connection.execute("SELECT count(*) FROM action_rows").fetchone()[0]
        account_summary = defaultdict(lambda: Counter())
        account_rows = stream_rows(connection, "SELECT p.*,r.* EXCLUDE(order_key),n.order_execution_parts FROM positions p LEFT JOIN request_metadata r USING(order_key) LEFT JOIN order_part_counts n USING(order_key) ORDER BY p.account,p.position_key,p.block,p.timestamp")
        candidate_count, seen_order_groups = 0, set()
        for (account, key), iterator in itertools.groupby(account_rows, key=lambda row: (row["account"], row["position_key"])):
            rows = list(iterator)
            time_ordered = sorted(rows, key=lambda item: (item["timestamp"], item["block"]))
            times = [item["timestamp"] for item in time_ordered]
            # One reusable key at a time, rather than all account histories in RAM.
            segments, mapping = process_position(rows, coverage, writer)
            segments_by_id = {row["fragment_id"]: row for row in segments}
            account_summary[account]["source_events"] += len(rows)
            account_summary[account]["position_keys"] += 1
            account_summary[account]["has_acquisition_events"] += sum(row["has_acquisition"] for row in rows)
            account_summary[account]["native_unresolved_tie_events"] += sum(mapping.get(row["source_identity"]) is None for row in rows)
            account_summary[account]["anchored_fragments"] += sum(row["opening_anchored"] for row in segments)
            account_summary[account]["carry_in_unresolved_fragments"] += sum(row["carry_in_state_unresolved"] for row in segments)
            account_summary[account]["observed_terminal_fragments"] += sum(row["terminal_zero_observed"] for row in segments)
            for row in rows:
                if row["change_type"] != "increase" or int(row["size_delta_usd_raw"]) <= 0:
                    continue
                request = {field: row.get("request__" + field) for field in request_fields} if row.get("request_count") == 1 else None
                multiple_parts = row["order_execution_parts"] > 1
                request_link = bool(request and not row.get("order_action_conflict")
                                    and str(request.get("account") or "").lower() == account
                                    and (request.get("positionKey") is None or request["positionKey"] == key)
                                    and (request.get("marketAddress") is None or request["marketAddress"].lower() == row["market"]))
                cutoff = request["timestamp"] if request_link and isinstance(request["timestamp"], int) and request["timestamp"] < row["timestamp"] else None
                index = bisect_left(times, cutoff) if cutoff is not None else 0
                prior_state = time_ordered[index - 1] if index else None
                boundary_ties = cutoff is not None and index < len(times) and times[index] == cutoff
                prior_ambiguous = bool(index > 1 and time_ordered[index - 2]["block"] == prior_state["block"])
                quiet_complete = bool(prior_state and coverage.gap(row, prior_state["timestamp"], cutoff + 1))
                inferred_flat = bool(cutoff is not None and not prior_state and coverage.account_from_inception(account, cutoff + 1))
                selected_verified = bool(cutoff is not None and not multiple_parts and not boundary_ties and not prior_ambiguous and not row["source_conflict"]
                                         and not (prior_state and prior_state["source_conflict"])
                                         and (quiet_complete or inferred_flat))
                candidate_id = "42161:v2:potential-increase:" + row["order_key"]
                fragment = segments_by_id.get(mapping.get(row["source_identity"]))
                candidate = {
                    "candidate_id": candidate_id, "protocol_version": "v2", "account": account,
                    "position_key": key if not multiple_parts else request.get("positionKey") if request else None,
                    "order_key": row["order_key"],
                    "information_cutoff_timestamp": cutoff,
                    "request_source_identity": "42161:v2:tradeActions:" + request["id"] if request else None,
                    "requested_size_delta_usd_raw": request["sizeDeltaUsd"] if request else None,
                    "requested_collateral_delta_raw": request["initialCollateralDeltaAmount"] if request else None,
                    "requested_collateral_token": request["initialCollateralTokenAddress"] if request else None,
                    "requested_is_long": request["isLong"] if request else None,
                    "requested_order_type": request["orderType"] if request else None,
                    "requested_trigger_price_raw": request["triggerPrice"] if request else None,
                    "requested_acceptable_price_raw": request["acceptablePrice"] if request else None,
                    "last_observed_prior_size_usd_raw": prior_state["size_usd_raw"] if prior_state and not multiple_parts else None,
                    "last_observed_prior_state_source_identity": prior_state["source_identity"] if prior_state and not multiple_parts else None,
                    "verified_pre_request_selected_size_usd_raw": prior_state["size_usd_raw"] if selected_verified and prior_state else "0" if selected_verified else None,
                    "selected_position_pre_request_state_supported": selected_verified,
                    "request_time_known": cutoff is not None, "request_position_link_consistent": request_link,
                    "full_order_history_and_amendments_verified": False,
                    "grouping_rule": "one inventory candidate per observed order key; multiple execution parts flagged unresolved; TWAP consolidation not certified",
                    "native_request_event_order_verified": False,
                    "reconstructed_defined_account_exposure": False,
                    "price_path_supported": False, "historical_rules_costs_supported": False,
                    "reconciled_account_capital_cashflows": False, "full_experiment_ready": False,
                    "eligibility_reason": "partial market/account inventory and unverified native request/amendment grouping; inspect independent flags"}
                if row["order_key"] not in seen_order_groups:
                    writer.emit("gate_candidates", candidate)
                    seen_order_groups.add(row["order_key"])
                    candidate_count += 1
                writer.emit("observed_outcomes", {
                    "candidate_id": candidate_id, "outcome_id": row["source_identity"],
                    "relation_to_candidate": "one row per observed execution part; may be multiple parts per order candidate",
                    "observed_amendment_count": row.get("observed_update_count", 0),
                    "order_group_has_multiple_unresolved_execution_parts": multiple_parts,
                    "fragment_id": mapping.get(row["source_identity"]),
                    "execution_source_identity": row["source_identity"], "execution_timestamp": row["timestamp"],
                    "terminal_source_identity": fragment["last_source_identity"] if fragment and fragment["terminal_zero_observed"] else None,
                    "terminal_timestamp": fragment["last_timestamp"] if fragment and fragment["terminal_zero_observed"] else None,
                    "last_collected_timestamp": fragment["last_timestamp"] if fragment else row["timestamp"],
                    "observed_or_censored": fragment["observed_or_censored"] if fragment else "censored_unresolved_event_order",
                    "complete_observed_fragment_followup": bool(fragment and fragment["terminal_zero_observed"]),
                    "full_lifecycle_opening_anchored": bool(fragment and fragment["opening_anchored"]),
                    "liquidation_label": None, "fixed_horizon_outcome": False, "counterfactual_outcome": None,
                    "historical_publication_available_at": None,
                    "definition": "observed zero-size terminal in covered fragment under subsequent trader actions; otherwise censored"})

        # Compact account holding intervals are snapshots of last observed states.
        # A partial-account sum is labelled separately and is never emitted as equity.
        for account, iterator in itertools.groupby(stream_rows(connection, "SELECT * FROM positions ORDER BY account,block,timestamp"), key=lambda row: row["account"]):
            states, previous_interval = {}, None
            for block, events in itertools.groupby(iterator, key=lambda row: row["block"]):
                events = list(events)
                timestamp = min(row["timestamp"] for row in events)
                if previous_interval:
                    previous_interval["end"] = timestamp
                    previous_interval["end_block"] = block
                    previous_interval["holding_interval_state_supported"] = (previous_interval["state_snapshot_at_start_supported"]
                                                                                and coverage.account_from_inception(account, timestamp + 1))
                    previous_interval["reconstructed_defined_account_exposure"] = previous_interval["holding_interval_state_supported"]
                    writer.emit("account_state_intervals", previous_interval)
                by_key = defaultdict(list)
                for event in events:
                    by_key[event["position_key"]].append(event)
                for key, changes in by_key.items():
                    group, supported = next(ordered_groups(changes))
                    states[key] = group[-1] if supported else None
                known = [row for row in states.values() if row is not None]
                full = coverage.account_from_inception(account, timestamp + 1) and all(row is not None for row in states.values())
                full = full and all(not row["source_conflict"] and coverage.gap(row, row["timestamp"], timestamp + 1) for row in known)
                total = str(sum(int(row["size_usd_raw"]) for row in known))
                previous_interval = {"interval_id": f"42161:v2:{account}:after-block:{block}",
                                     "protocol_version": "v2", "account": account, "start": timestamp, "start_block": block,
                                     "end": None, "end_block": None,
                                     "partial_last_observed_size_sum_usd_raw": total,
                                     "verified_indexed_v2_gross_size_at_start_usd_raw": total if full else None,
                                     "known_observed_position_keys": len(known),
                                     "unresolved_same_block_position_keys": sum(row is None for row in states.values()),
                                     "observed_open_position_count": sum(int(row["size_usd_raw"]) > 0 for row in known),
                                     "state_snapshot_at_start_supported": full,
                                     "holding_interval_state_supported": False,
                                     "reconstructed_defined_account_exposure": False,
                                     "account_boundary": "indexed Arbitrum V2 positions only; all markets required",
                                     "position_state_references_json": canonical(sorted(row["source_identity"] for row in known)),
                                     "native_within_block_order_verified": False,
                                     "cross_version_exposure_verified": False, "account_equity_usd": None,
                                     "reconciled_account_capital_cashflows": False,
                                     "censored_at_collection_boundary": False}
            if previous_interval:
                previous_interval["censored_at_collection_boundary"] = True
                writer.emit("account_state_intervals", previous_interval)
            counts = account_summary[account]
            writer.emit("account_inventory", {"protocol_version": "v2", "account": account, **dict(counts),
                                               "full_indexed_history_through_last_event": coverage.account_from_inception(account, timestamp + 1),
                                               "cross_version_exposure_verified": False,
                                               "reconciled_account_capital_cashflows": False,
                                               "representative_person_count": None})
        files = writer.finish()
        totals["potential_increase_candidates"] = candidate_count
        totals["distinct_v2_accounts"] = len(account_summary)
        result = {"status": "tentative_committed_source_reconstruction", "generation": generation,
                  "full_population_complete": False, "native_order_for_new_graphql_verified": False,
                  "files": files, "counts": dict(writer.counts), "source_counts": totals,
                  "source_parts": provenance, "reference_included": reference_ready,
                  "source_fingerprint": fingerprint,
                  "limitations": ["New source state rows are observed post-event states; complete historical account equity is not inferred.",
                                  "Fragment openings require reference evidence, covered prior zero, or complete all-market indexed inception recovery.",
                                  "Same-position/block ties without native transaction order terminate fragments; source IDs never resolve them.",
                                  "Missing indexed intervals and nonzero size residuals split fragments and censor follow-up.",
                                  "Potential increase rows are not certified training decisions; missing request time stays null and TWAP/amendment grouping is pending.",
                                  "Partial last-observed size sums are not current complete account exposure, equity or collateral buffers.",
                                  "V1 reconstruction has its own version-specific module; this generation never migrates V1 into V2."]}
        store.save("manifests/acquired-preparation.json", result)
        return result
    finally:
        connection.close()
        if original_allowance is not None:
            store.allowance = original_allowance
