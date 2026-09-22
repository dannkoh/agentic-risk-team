#!/usr/bin/env python3
"""Read committed GMX checkpoints and Parquet into incremental offline reports.

No acquisition, queue changes, progress resets, or accounting inference occurs.
An active collector may commit further pages after this report's snapshot.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import statistics


FLAGS = ["complete_indexed_extraction", "reconstructed_position_state",
         "reconstructed_defined_account_exposure", "supported_market_price_path",
         "supported_historical_rules_costs", "reconciled_account_capital_cashflows",
         "adequate_outcome_followup"]
REFERENCE_ENTITIES = {"position_events": "positionChanges", "orders": "tradeActions",
                      "candles": "candles", "oracle_observations": "OraclePriceUpdate",
                      "market_definitions": "markets", "risk_parameter_observations": "rule_observations",
                      "charge_checkpoints": "accrual_checkpoints", "credited_funding_anchors": "funding_anchors"}
REFERENCE_ENTITIES.update({"vault_events": "vaultLogs", "block_headers": "blockHeaders",
                           "receipt_references": "receiptReferences",
                           "collateral_transfer_observations": "collateralTransfers",
                           "legacy_chainlink_observations": "chainlinkPrices",
                           "daily_funding_buckets": "fundingRates"})


def read_json(path, default=None):
    return json.loads(Path(path).read_text()) if Path(path).exists() else default


def digest(value):
    return hashlib.sha256(value).hexdigest()


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def read_journal(path):
    """A writer may be appending the last line; only consume complete records."""
    if not path.exists():
        return [], False
    body = path.read_bytes()
    incomplete = bool(body and not body.endswith(b"\n"))
    lines = body.splitlines()
    if incomplete:
        lines = lines[:-1]
    return [json.loads(line) for line in lines if line.strip()], incomplete


def query(connection, sql):
    cursor = connection.execute(sql)
    keys = [field[0] for field in cursor.description]
    return [dict(zip(keys, row)) for row in cursor.fetchall()]


def csv_bytes(rows, columns=None):
    columns = columns or sorted({key for row in rows for key in row})
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def filesystem_sizes(root):
    sizes = Counter()
    for parent, directories, files in os.walk(root):
        directories[:] = [name for name in directories if not Path(parent, name).is_symlink()]
        for name in files:
            path = Path(parent, name)
            if path.is_symlink():
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue  # A collector atomically replaced a temporary part.
            relative = path.relative_to(root)
            sizes["dataset_logical_bytes"] += stat.st_size
            sizes["dataset_allocated_bytes"] += getattr(stat, "st_blocks", (stat.st_size + 511) // 512) * 512
            sizes["category_" + relative.parts[0] + "_bytes"] += stat.st_size
            if relative.parts[0] == "raw":
                sizes["compressed_acquisition_raw_bytes"] += stat.st_size
            if path.suffix == ".parquet":
                sizes["all_parquet_bytes"] += stat.st_size
            if path.name.endswith(".tmp") and "reference-handoff-2026-09-14" not in relative.parts or any(part.startswith("duckdb") for part in relative.parts):
                sizes["temporary_bytes_at_scan"] += stat.st_size
    return dict(sizes)


def spill_cap_bytes(config, volume, dataset_bytes):
    """Bound one DuckDB session by current free space and total data allowance."""
    setting = "duckdb_report_max_temp_bytes"
    # The 3.46-million-occurrence snapshot exceeded 1 GiB during distinct
    # per-task aggregation. Keep a bounded allowance, still clamped to reserve
    # and dataset headroom, as the full historical population grows.
    configured = config.get(setting, 8 * 1024**3)
    if type(configured) is not int or configured <= 0:
        raise ValueError(setting + " must be a positive integer number of bytes")
    reserve = max(config["minimum_free_bytes"], int(volume.total * config["reserve_disk_fraction"]))
    output_headroom = 256 * 1024 * 1024
    available = min(volume.free - reserve, config["maximum_dataset_bytes"] - dataset_bytes) - output_headroom
    if available <= 0:
        raise RuntimeError("Insufficient space for DuckDB spill while preserving disk reserve, "
                           "dataset allowance and 256 MiB output headroom")
    return min(configured, available)


def query_resources(config):
    """Keep reporting separate from the collector's smaller per-query budget."""
    memory = config.get("duckdb_report_memory_bytes", 12 * 1024**3)
    threads = config.get("duckdb_report_threads", 4)
    if type(memory) is not int or not 0 < memory <= 64 * 1024**3:
        raise ValueError("duckdb_report_memory_bytes must be a positive integer no greater than 64 GiB")
    if type(threads) is not int or not 1 <= threads <= 16:
        raise ValueError("duckdb_report_threads must be an integer from 1 through 16")
    return {"memory_limit_bytes": memory, "threads": threads}


def save(root, relative, body, config, measured_bytes):
    volume = shutil.disk_usage(root)
    reserve = max(config["minimum_free_bytes"], int(volume.total * config["reserve_disk_fraction"]))
    if volume.free - len(body) - 8192 < reserve or measured_bytes + len(body) > config["maximum_dataset_bytes"]:
        raise RuntimeError("Report would cross dataset/free-space reserve")
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def parquet_bytes(rows):
    import pyarrow as pa
    import pyarrow.parquet as pq
    columns = sorted({key for row in rows for key in row})
    arrays = {}
    for key in columns:
        values = [row.get(key) for row in rows]
        arrays[key] = pa.array(values, type=pa.string() if not any(value is not None for value in values) else None)
    buffer = pa.BufferOutputStream()
    pq.write_table(pa.table(arrays), buffer, compression="zstd")
    return buffer.getvalue().to_pybytes()


def record_projection(connection, paths, origin, fallback_entity, view_name):
    """Common identity/count projection; all money stays in the source tables."""
    files = "[" + ",".join(literal(path) for path in paths) + "]"
    source = f"read_parquet({files}, union_by_name=true, hive_partitioning=false)"
    schema = connection.execute("DESCRIBE SELECT * FROM " + source).fetchall()
    fields = {row[0] for row in schema}
    def choose(*names, default="NULL", cast="VARCHAR"):
        values = [f"TRY_CAST(src.{identifier(name)} AS {cast})" for name in names if name in fields]
        if not values:
            return default
        return "coalesce(" + ",".join(values + [default]) + ")"
    reference_v1 = origin == "reference" and any("/tables/reference_v1/" in str(path) for path in paths)
    protocol = choose("protocol_version", "protocol", default=literal("v1" if reference_v1 else "v2"))
    entity = choose("source_entity", default=literal(fallback_entity))
    source_id = choose("source_identity", "source_id")
    if "source_id" not in fields and "source_identity" not in fields:
        # Reference contextual tables are separate row observations, sometimes
        # repeated per audited episode. No fabricated chain log is assigned.
        source_id = "concat(" + literal("reference:" + fallback_entity + ":") + "," + choose("provenance_sha256", "source_sha256", default="''") + ",':'," + choose("provenance_row_index", "source_row_index", default="'unknown'") + ",':'," + choose("account_case", "episode", default="''") + ")"
        if "id" in fields:
            source_id = "concat('42161:'," + protocol + ",':'," + entity + ",':'," + choose("id") + ")"
    normalized_id = "regexp_replace(" + source_id + ", '^(squid|graph|rpc_logs):', '')"
    if fallback_entity == "blockHeaders":
        protocol = literal("chain")
        normalized_id = "concat('42161:chain:blockHeaders:',lower(" + choose("block_hash", "id") + "))"
    elif fallback_entity == "receiptReferences":
        protocol = literal("chain")
        normalized_id = "concat('42161:chain:receiptReferences:',lower(" + choose("transaction_hash") + "))"
    elif fallback_entity == "collateralTransfers":
        normalized_id = "concat('42161:chain:collateralTransfers:'," + choose("native_log_identity") + ")"
    if fallback_entity == "candles":
        protocol = literal("shared")
        family = choose("source_family", default=literal("gmx_http_ohlc") if origin == "reference" else "'unknown'")
        normalized_id = "concat('42161:shared:chart:'," + family + ",':'," + choose("symbol") + ",':'," + choose("period_seconds") + ",':'," + choose("bar_start_timestamp") + ")"
    timestamp = choose("source_timestamp_seconds", "timestamp", "blockTimestamp", "block_timestamp", "bar_start_timestamp", "snapshotTimestamp", "source_snapshot_timestamp_seconds", cast="BIGINT")
    if "timestamp_status" in fields:
        # Native RPC extension fields may be zero or otherwise unverified; an
        # explicit pending-header status takes precedence over that fallback.
        timestamp = "CASE WHEN src.timestamp_status IN ('pending_hash_verified_block_header_join','requires-matching-header','not-retained-for-this-block') THEN NULL ELSE " + timestamp + " END"
    asset = choose("decision_asset", "asset", "symbol")
    if fallback_entity in ("positionChanges", "tradeActions") and origin == "reference":
        # Actual token-address mapping from saved indexed markets. Unknowns stay
        # unclassified; never assign the episode's BTC/ETH label to other positions.
        market = choose("market_canonical", "market", "marketAddress")
        asset = "coalesce((SELECT asset FROM report_market_assets m WHERE lower(" + market + ")=m.market), " + asset + ")"
    order = choose("order_key", "orderKey")
    account = "lower(" + choose("account_canonical", "account", "trader") + ")"
    event = choose("eventName", "event_name")
    task = choose("source_task_id")
    is_execution = "(" + event + " = 'OrderExecuted')"
    is_position_execution = "(" + entity + " = 'positionChanges' OR (" + entity + " = 'vaultLogs' AND " + event + " IN ('IncreasePosition','DecreasePosition','LiquidatePosition')))"
    sql = f"SELECT {literal(origin)} origin,{protocol} protocol,{entity} entity,{normalized_id} source_identity,{account} account,{asset} asset,{order} order_key,{timestamp} observed_timestamp,{event} event_name,{task} source_task_id,coalesce({is_execution},false) is_order_execution,coalesce({is_position_execution},false) is_position_execution FROM {source} AS src"
    view_sql = f"CREATE TEMP VIEW {view_name} AS " + sql
    connection.execute(view_sql)
    return {"origin": origin, "logical_table": fallback_entity,
            "file_count": len(paths), "columns": [{"name": row[0], "type": row[1]} for row in schema],
            "view": view_name, "view_sql": view_sql}


def report(data_root, reference_root=None):
    import duckdb
    import pyarrow.parquet as pq

    root = Path(data_root).resolve()
    config = read_json(root / "config.json")
    if not config or Path(config["data_root"]).resolve() != root:
        raise ValueError("Expected frozen config for data root")
    resources = query_resources(config)
    began = datetime.now(timezone.utc).isoformat()
    inventory = read_json(root / "checkpoints/inventory.json", [])
    related, related_partial = read_journal(root / "manifests/related-tasks.jsonl")
    tasks = {task["id"]: task for task in inventory + related}
    checkpoints = {}
    committed = {}
    for task_id, task in tasks.items():
        checkpoint = read_json(root / "checkpoints/chunks" / (digest(task_id.encode()) + ".json"), {})
        checkpoints[task_id] = checkpoint
        for page in checkpoint.get("pages", []):
            if page.get("parquet_ref"):
                committed[page["parquet_ref"]] = {"task_id": task_id, "page": page, "task": task}
            for part in page.get("parquet_parts", []):
                committed[part["path"]] = {"task_id": task_id,
                                           "page": dict(page, rows=part["rows"]), "task": task}
    journal, journal_partial = read_journal(root / "manifests/requests.jsonl")
    reference_manifest = read_json(root / "manifests/reference-preparation.json", {})
    reference_v1_manifest = read_json(root / "manifests/reference-v1-preparation.json", {})
    acquired_manifest = read_json(root / "manifests/acquired-preparation.json", {})
    acquired_v1_manifest = read_json(root / "manifests/acquired-v1-preparation.json", {})
    if reference_root is not None and reference_manifest.get("reference_root"):
        if Path(reference_root).resolve() != Path(reference_manifest["reference_root"]).resolve():
            raise ValueError("Requested reference root differs from the prepared table provenance")
    reference_ready = reference_manifest.get("status") == "complete_selected_reference_slice"
    sizes = filesystem_sizes(root)
    spill_limit = spill_cap_bytes(config, shutil.disk_usage(root), sizes.get("dataset_logical_bytes", 0))
    resources["initial_max_temp_bytes"] = spill_limit
    connection = duckdb.connect()
    independent = None
    try:
        memory_sql = "SET memory_limit = " + literal(str(resources["memory_limit_bytes"]) + "B")
        thread_sql = "SET threads = " + str(resources["threads"])
        connection.execute(memory_sql)
        connection.execute(thread_sql)
        spill = root / "work/duckdb-report"
        spill.mkdir(parents=True, exist_ok=True)
        connection.execute("SET temp_directory = " + literal(spill))
        connection.execute("SET max_temp_directory_size = " + literal(str(spill_limit) + "B"))

        # Mappings include all indexed markets, even if not currently listed.
        market_rows = []
        mapping_path = root / "manifests/schemas/v2-preflight/market-status.response.json.gz"
        if mapping_path.exists():
            import gzip
            raw_markets = json.loads(gzip.decompress(mapping_path.read_bytes()))["data"]["markets"]
            from gmx_local_v2 import INDEX_ASSETS
            market_rows = [{"market": row["id"].lower(), "asset": INDEX_ASSETS.get(row["indexToken"].lower())}
                           for row in raw_markets]
        import pyarrow as pa
        connection.register("report_market_assets", pa.Table.from_pylist(market_rows) if market_rows else
                            pa.table({"market": pa.array([], type=pa.string()), "asset": pa.array([], type=pa.string())}))
        setup_sql = [memory_sql,
                     "SET temp_directory = " + literal(spill),
                     "SET max_temp_directory_size = " + literal(str(spill_limit) + "B"),
                     thread_sql,
                     "CREATE TEMP TABLE report_market_assets (market VARCHAR,asset VARCHAR)"]
        if market_rows:
            setup_sql.append("INSERT INTO report_market_assets VALUES " + ",".join(
                "(" + literal(row["market"]) + "," + (literal(row["asset"]) if row["asset"] else "NULL") + ")" for row in market_rows))

        groups = defaultdict(list)
        for relative in committed:
            groups[("acquisition", Path(relative).parts[2])].append(str(root / relative))
        if reference_ready:
            for relative in reference_manifest.get("files", {}):
                if relative.startswith("tables/reference_evidence/"):
                    groups[("reference", Path(relative).stem)].append(str(root / relative))
        if reference_v1_manifest.get("status") == "complete_selected_reference_preparation":
            for relative in reference_v1_manifest.get("files", {}):
                if relative.startswith("tables/reference_v1/"):
                    groups[("reference", Path(relative).stem)].append(str(root / relative))
        dictionary = []
        for index, ((origin, table), paths) in enumerate(sorted(groups.items())):
            fallback = REFERENCE_ENTITIES.get(table, table)
            dictionary.append(record_projection(connection, sorted(paths), origin, fallback, f"records_{index}"))
            setup_sql.append(dictionary[-1]["view_sql"])
        if dictionary:
            records_sql = "CREATE TEMP VIEW records AS " + " UNION ALL ".join("SELECT * FROM " + item["view"] for item in dictionary)
        else:
            records_sql = "CREATE TEMP VIEW records AS SELECT CAST(NULL AS VARCHAR) origin,CAST(NULL AS VARCHAR) protocol,CAST(NULL AS VARCHAR) entity,CAST(NULL AS VARCHAR) source_identity,CAST(NULL AS VARCHAR) account,CAST(NULL AS VARCHAR) asset,CAST(NULL AS VARCHAR) order_key,CAST(NULL AS BIGINT) observed_timestamp,CAST(NULL AS VARCHAR) event_name,CAST(NULL AS VARCHAR) source_task_id,false is_order_execution,false is_position_execution WHERE false"
        for sql in [records_sql,
                    "CREATE TEMP VIEW unique_by_origin AS SELECT * FROM records QUALIFY row_number() OVER (PARTITION BY origin,source_identity ORDER BY source_task_id NULLS LAST)=1",
                    "CREATE TEMP VIEW unique_all_origins AS SELECT * FROM unique_by_origin QUALIFY row_number() OVER (PARTITION BY source_identity ORDER BY origin)=1"]:
            connection.execute(sql)
            setup_sql.append(sql)
        source_summary = query(connection, """SELECT origin,protocol,entity,count(*) unique_source_records,
            count(DISTINCT account) distinct_accounts,count(DISTINCT order_key) distinct_order_keys,
            count(*) FILTER(WHERE is_order_execution) observed_order_execution_records,
            count(*) FILTER(WHERE is_position_execution) observed_position_execution_records,
            min(observed_timestamp) first_observed_timestamp,max(observed_timestamp) last_observed_timestamp
            FROM unique_by_origin GROUP BY origin,protocol,entity ORDER BY origin,protocol,entity""")
        month_summary = query(connection, """SELECT origin,protocol,entity,coalesce(asset,'unclassified') asset,
            strftime(to_timestamp(observed_timestamp),'%Y-%m') AS "month",count(*) unique_source_records,
            count(DISTINCT account) distinct_accounts,count(DISTINCT order_key) distinct_order_keys,
            count(*) FILTER(WHERE is_order_execution) observed_order_execution_records,
            count(*) FILTER(WHERE is_position_execution) observed_position_execution_records,
            min(observed_timestamp) first_observed_timestamp,max(observed_timestamp) last_observed_timestamp
            FROM unique_by_origin GROUP BY origin,protocol,entity,asset,"month" ORDER BY origin,protocol,entity,"month",asset""")
        by_task = {row["source_task_id"]: row for row in query(connection, """SELECT source_task_id,
            count(DISTINCT source_identity) unique_source_records,count(DISTINCT account) distinct_accounts,
            count(DISTINCT order_key) distinct_order_keys,min(observed_timestamp) first_observed_timestamp,
            max(observed_timestamp) last_observed_timestamp FROM records WHERE origin='acquisition' GROUP BY source_task_id""")}
        overlap = query(connection, """SELECT entity,count(*) overlap_reference_and_acquisition FROM
            (SELECT entity,source_identity FROM unique_by_origin GROUP BY entity,source_identity HAVING count(DISTINCT origin)>1)
            GROUP BY entity ORDER BY entity""")
        combined = query(connection, """SELECT protocol,entity,count(*) unique_source_records,
            count(DISTINCT account) distinct_accounts,count(DISTINCT order_key) distinct_order_keys
            FROM unique_all_origins GROUP BY protocol,entity ORDER BY protocol,entity""")

        coverage, gaps = [], []
        status_counts = Counter()
        for task_id, task in sorted(tasks.items()):
            cp = checkpoints[task_id]
            status = cp.get("status", "pending")
            status_counts[status] += 1
            returned = by_task.get(task_id, {})
            start = task.get("start")
            row = {"coverage_kind": "requested_chunk", "origin": "acquisition", "protocol": task["protocol"],
                   "entity": task["entity"], "asset": task.get("asset") or "unclassified",
                   "month": datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m") if start is not None else None,
                   "task_id": task_id, "scope": task.get("scope"), "status": status,
                   "requested_start_inclusive": start, "requested_end_exclusive": task.get("end"),
                   "accepted_entity_rows": cp.get("rows", 0), "committed_pages": len(cp.get("pages", [])),
                   "count_before": cp.get("count_before"), "count_latest": cp.get("count_latest"),
                   "terminal_empty_page": cp.get("terminal_empty_page", False),
                   "complete_log_range_extraction": cp.get("complete_log_range_extraction", False),
                   "native_event_time_available": returned.get("first_observed_timestamp") is not None,
                   **{flag: False for flag in FLAGS},
                   **{key: value for key, value in returned.items() if key != "source_task_id"}}
            row["complete_indexed_extraction"] = bool(status == "complete" and cp.get("complete_indexed_extraction"))
            row["counted_remaining_source_rows"] = max(0, cp["count_latest"] - cp.get("rows", 0)) if cp.get("count_latest") is not None else None
            row["retrieval_interpretation"] = ("observed_empty_complete_query" if status == "complete" and cp.get("rows", 0) == 0
                                               else "query_complete_not_account_reconstructed" if status == "complete"
                                               else "available_response_collected_inspect_source_specific_coverage" if status == "available_response_collected"
                                               else "authenticated_global_interval_filtered_locally_no_new_response" if status == "available_evidence_reused" and cp.get("global_accounting_reuse")
                                               else "authenticated_original_header_evidence_reused_no_new_response" if status == "available_evidence_reused"
                                               else "unattempted" if not cp else "incomplete_or_failed_query")
            chart_coverage = cp.get("coverage", {})
            if chart_coverage:
                row["source_coverage_json"] = json.dumps(chart_coverage, sort_keys=True)
            if cp.get("global_accounting_reuse"):
                row["locally_covered_account_source_rows"] = chart_coverage.get("matching_source_rows")
                row["counted_remaining_source_rows"] = 0
                row["account_scope_locally_covered_by_global_query"] = True
                row["global_source_task_id"] = chart_coverage.get("global_task_id")
                row["global_mapping_provenance_json"] = json.dumps(cp["global_accounting_reuse"], sort_keys=True)
            if task.get("dialect") == "rpc_headers":
                row["requested_headers"] = len(task.get("blocks", []))
                row["reused_headers"] = chart_coverage.get("reused_headers", 0)
                row["newly_collected_headers"] = chart_coverage.get("newly_collected_headers", cp.get("rows", 0))
                row["all_requested_headers_verified"] = chart_coverage.get("all_requested_headers_verified", False)
            if chart_coverage and task.get("dialect") == "http_charts":
                row.update({"source_family": chart_coverage.get("source_family"),
                            "period_seconds": task.get("period_seconds"),
                            "requested_candle_interval_covered": chart_coverage.get("requested_candle_interval_covered"),
                            "response_rows": chart_coverage.get("response_rows"),
                            "cutoff_excluded_rows": chart_coverage.get("cutoff_excluded_rows"),
                            "flagged_open_rows_retained": chart_coverage.get("flagged_open_rows_retained"),
                            "native_limit_reached": chart_coverage.get("native_limit_reached"),
                            "actual_last_bar_end": chart_coverage.get("actual_last_bar_end")})
                for gap in chart_coverage.get("gaps", []):
                    gaps.append({"gap_kind": "chart_cadence_interval", "protocol": "shared", "entity": "candles",
                                 "asset": task.get("asset"), "task_id": task_id,
                                 "source_family": task.get("source_family"), "period_seconds": task.get("period_seconds"),
                                 "requested_start_inclusive": gap["start"], "requested_end_exclusive": gap["end_exclusive"],
                                 "status": "no_returned_chart_at_requested_cadence", "reason": gap["reason"]})
            coverage.append(row)
            if status not in ("complete", "available_response_collected", "available_evidence_reused"):
                gaps.append({"gap_kind": "acquisition_interval", "protocol": task["protocol"], "entity": task["entity"],
                             "asset": task.get("asset"), "task_id": task_id, "requested_start_inclusive": start,
                             "requested_end_exclusive": task.get("end"), "status": status,
                             "accepted_rows": cp.get("rows", 0), "reason": cp.get("error") if status in ("deferred", "validation_failed") else "queued or partially committed; returned data do not establish full interval coverage",
                             "retry_at_epoch": cp.get("retry_at")})
        for row in month_summary:
            coverage.append({"coverage_kind": "observed_unique_month", **row,
                             "status": "observations_only", "requested_start_inclusive": None,
                             "requested_end_exclusive": None,
                             "scope": "selected reference windows" if row["origin"] == "reference" else "committed source records; use requested_chunk rows for termination",
                             **{flag: None for flag in FLAGS}})
        reference_eligibility = reference_manifest.get("eligibility", {})
        independent_counts = {
            "complete_indexed_extraction": {"count": reference_eligibility.get("complete_selected_indexed_accounts", 0), "unit": "selected V2 accounts through case cutoff"},
            "reconstructed_position_state": {"count": reference_eligibility.get("reconstructed_position_size_events", 0), "unit": "size-reconciled events; observed collateral not full settlement"},
            "reconstructed_defined_account_exposure": {"count": reference_eligibility.get("complete_selected_indexed_accounts", 0), "unit": "V2 indexed position portfolios; no V1 overlap certification"},
            "supported_market_price_path": {"count": 0, "unit": "certified continuous contract risk paths; native candle context separately retained"},
            "supported_historical_rules_costs": {"count": 0, "unit": "complete historical rule/cost paths"},
            "reconciled_account_capital_cashflows": {"count": 0, "unit": "full reconciled account equity trajectories"},
            "adequate_outcome_followup": {"count": reference_eligibility.get("observed_closed_lifecycles", 0), "unit": "observed terminal lifecycles; no fixed horizon or individual settlement certification"},
        }
        for flag, entry in independent_counts.items():
            coverage.append({"coverage_kind": "reference_eligibility", "origin": "reference", "protocol": "v2",
                             "entity": "eligibility", "status": "selected_evidence", "eligibility_dimension": flag,
                             "eligible_count": entry["count"], "eligibility_unit": entry["unit"]})
        v1_counts = reference_v1_manifest.get("counts", {})
        v1_eligibility = {
            "complete_indexed_extraction": {"count": 0, "unit": "indexed-account histories; main V1 native log ranges are separately complete"},
            "reconstructed_position_state": {"count": v1_counts.get("audited_lifecycles", 0), "unit": "selected V1 audited lifecycles; 81 ordinary USD residual checks and one anchored liquidation"},
            "reconstructed_defined_account_exposure": {"count": 0, "unit": "complete V1 account portfolios"},
            "supported_market_price_path": {"count": 0, "unit": "continuous V1 contract risk paths"},
            "supported_historical_rules_costs": {"count": 0, "unit": "complete historical rule/cost coverage; actual selected charges retained"},
            "reconciled_account_capital_cashflows": {"count": 0, "unit": "complete account capital/cash-flow ledgers"},
            "adequate_outcome_followup": {"count": v1_counts.get("audited_lifecycles", 0), "unit": "selected terminal V1 position outcomes, no fixed horizon or account-return certification"},
        }
        for flag, entry in v1_eligibility.items():
            coverage.append({"coverage_kind": "reference_eligibility", "origin": "reference", "protocol": "v1",
                             "entity": "eligibility", "status": "selected_evidence", "eligibility_dimension": flag,
                             "eligible_count": entry["count"], "eligibility_unit": entry["unit"]})
        inventory_count_files = [str(root / path) for path, item in committed.items() if item["task"]["entity"] == "inventory_counts"]
        inventory_counts = []
        if inventory_count_files:
            source = "read_parquet([" + ",".join(literal(path) for path in sorted(inventory_count_files)) + "],union_by_name=true,hive_partitioning=false)"
            inventory_counts = query(connection, "SELECT DISTINCT counted_entity,decision_asset,TRY_CAST(indexed_row_count AS BIGINT) indexed_row_count,TRY_CAST(interval_start_timestamp AS BIGINT) interval_start_timestamp,TRY_CAST(interval_end_exclusive_timestamp AS BIGINT) interval_end_exclusive_timestamp,filter_json FROM " + source + " ORDER BY interval_start_timestamp,counted_entity,decision_asset")
            for count in inventory_counts:
                coverage.append({"coverage_kind": "indexer_count_observation", "origin": "acquisition", "protocol": "v2",
                                 "entity": count["counted_entity"], "asset": count["decision_asset"],
                                 "requested_start_inclusive": count["interval_start_timestamp"],
                                 "requested_end_exclusive": count["interval_end_exclusive_timestamp"],
                                 "month": datetime.fromtimestamp(count["interval_start_timestamp"], timezone.utc).strftime("%Y-%m"),
                                 "indexed_count_observation": count["indexed_row_count"],
                                 "count_filter_json": count["filter_json"], "status": "count_only_not_full_record_download"})
        if acquired_manifest:
            for name, count in acquired_manifest.get("counts", {}).items():
                coverage.append({"coverage_kind": "acquired_tentative_reconstruction", "origin": "combined_reference_and_acquisition",
                                 "protocol": "v2", "entity": name, "status": acquired_manifest.get("status"),
                                 "derived_row_count": count, "generation": acquired_manifest.get("generation"),
                                 "scope": "tentative fragments/candidates with independent row flags, not eligible training count"})
        if acquired_v1_manifest:
            for name, count in acquired_v1_manifest.get("counts", {}).items():
                coverage.append({"coverage_kind": "acquired_tentative_reconstruction", "origin": "combined_reference_and_acquisition",
                                 "protocol": "v1", "entity": name, "status": acquired_v1_manifest.get("status"),
                                 "derived_row_count": count, "generation": acquired_v1_manifest.get("generation"),
                                 "scope": "native V1 source-qualified state/fragment inventory; not a training population"})
            for table, counts in acquired_v1_manifest.get("row_eligibility_counts", {}).items():
                for dimension in FLAGS:
                    coverage.append({"coverage_kind": "acquired_v1_row_eligibility", "origin": "combined_reference_and_acquisition",
                                     "protocol": "v1", "entity": table, "eligibility_dimension": dimension,
                                     "eligible_count": counts.get(dimension), "status": "inspect_independent_row_flags",
                                     "scope": "count of rows explicitly true for this dimension; absent flag is unknown, not zero; selected reference overlaps remain included"})
        for code, reason in [
            ("new_account_reconstruction", "Acquired BTC/ETH market records are not complete account portfolios; collect all relevant account history and anchors before eligibility."),
            ("five_year_population", "The fixed study remains the collection objective. Completed selected intervals do not establish all-market or all-account completeness."),
            ("native_price_path", "Irregular oracle/indexed observations and chart context do not certify an uninterrupted liquidation valuation path."),
            ("historical_rules_costs", "Effective rules, deployments, state accumulators and complete liability paths remain unresolved; observed charges remain authoritative."),
            ("account_capital", "Unknown custody, pending liabilities and complete cash-flow anchors prevent account return/Sharpe calculations."),
            ("open_reference_lifecycles", "Five reference lifecycles remain censored at individual case cutoffs; unknown outcomes are not safe labels."),
            ("historical_publication_latency", "Source/event/candle times are retained; actual historical public availability is not generally established."),
        ]:
            gaps.append({"gap_kind": code, "status": "unresolved", "reason": reason})

        # Measured request/retention rates: these exclude separate preflight and
        # historical transfer ledgers, which are retained in their own manifests.
        finished = [row for row in journal if row.get("event") == "finished"]
        successful = [row for row in finished if row.get("success")]
        requests_by_raw = {row["raw_ref"]: row for row in successful}
        elapsed_network = sum(row.get("elapsed_seconds", 0) for row in finished)
        counters = read_json(root / "checkpoints/counters.json", {})
        sample_groups = defaultdict(list)
        sample_pages = {}
        for relative, item in committed.items():
            page, task = item["page"], item["task"]
            request = requests_by_raw.get(page["raw_ref"])
            if request and page["rows"] > 0:
                sample = sample_pages.setdefault((task["id"], page["raw_ref"]), {
                    "rows": 0, "compressed_raw_bytes": request["stored_bytes"],
                    "parquet_bytes": 0, "elapsed_seconds": request["elapsed_seconds"], "start": task.get("start"),
                    "protocol": task["protocol"], "entity": task["entity"]})
                sample["rows"] += page["rows"]
                sample["parquet_bytes"] += (root / relative).stat().st_size
        for sample in sample_pages.values():
            sample_groups[(sample["protocol"], sample["entity"])].append(sample)
        measured = []
        for (protocol, entity), samples in sorted(sample_groups.items()):
            rows = sum(item["rows"] for item in samples)
            raw_bytes = sum(item["compressed_raw_bytes"] for item in samples)
            table_bytes = sum(item["parquet_bytes"] for item in samples)
            dates = {datetime.fromtimestamp(item["start"], timezone.utc).date().isoformat()
                     for item in samples if item["start"] is not None}
            # A range is only computed for substantial multi-date measured samples
            # and known remaining counts; unknown untouched intervals stay unknown.
            enough = len(samples) >= 10 and len(dates) >= 3
            outstanding = [row for row in coverage if row.get("coverage_kind") == "requested_chunk"
                           and row["protocol"] == protocol and row["entity"] == entity and row["status"] not in ("complete", "available_response_collected", "available_evidence_reused")]
            known_remaining = sum(row["counted_remaining_source_rows"] for row in outstanding if row["counted_remaining_source_rows"] is not None)
            ratios = sorted((item["compressed_raw_bytes"] + item["parquet_bytes"]) / item["rows"] for item in samples)
            measured.append({"protocol": protocol, "entity": entity, "nonempty_pages": len(samples),
                             "sampled_dates": len(dates), "rows": rows,
                             "compressed_raw_bytes_per_row": raw_bytes / rows,
                             "parquet_bytes_per_row": table_bytes / rows,
                             "request_rows_per_second": rows / sum(item["elapsed_seconds"] for item in samples),
                             "known_remaining_rows": known_remaining,
                             "unmeasured_remaining_tasks": sum(row["counted_remaining_source_rows"] is None for row in outstanding),
                             "known_remaining_bytes_low": int(known_remaining * min(ratios)) if enough else None,
                             "known_remaining_bytes_base": int(known_remaining * statistics.median(ratios)) if enough else None,
                             "known_remaining_bytes_high": int(known_remaining * max(ratios)) if enough else None,
                             "full_population_byte_forecast": None, "full_population_duration_forecast": None})
        volume = shutil.disk_usage(root)
        reserve = max(config["minimum_free_bytes"], int(volume.total * config["reserve_disk_fraction"]))
        budget = {**sizes, "volume_total_bytes": volume.total, "volume_free_bytes": volume.free,
                  "reserve_bytes": reserve, "dataset_allowance_bytes": min(config["maximum_dataset_bytes"], sizes["dataset_logical_bytes"] + volume.free - reserve),
                  "finished_request_attempts": len(finished), "successful_request_attempts": len(successful),
                  "failed_request_attempts": len(finished)-len(successful),
                  "transferred_response_bytes": sum(row.get("response_bytes", 0) for row in finished),
                  "summed_request_elapsed_seconds": elapsed_network,
                  "cumulative_collector_active_seconds_at_checkpoint": counters.get("active_seconds"),
                  "successful_requests_per_active_hour": len(successful) * 3600 / counters["active_seconds"] if counters.get("active_seconds") else None,
                  "peak_temporary_bytes": None, "provider_spend_usd": 0,
                  "full_dataset_size_forecast": None, "full_dataset_duration_forecast": None,
                  "measurement_scope": "durable collector request journal only; preflight/handed-off HTTP attempts remain in separate source ledgers",
                  "by_entity": measured}

        # Exercise every saved query against this exact committed snapshot.
        examples = {
            "earliest_latest": "SELECT origin,protocol,entity,min(observed_timestamp) first_timestamp,max(observed_timestamp) last_timestamp,count(*) source_records FROM unique_by_origin GROUP BY origin,protocol,entity ORDER BY origin,protocol,entity;",
            "account_inventory": "SELECT origin,protocol,account,count(*) position_change_records,min(observed_timestamp) first_timestamp,max(observed_timestamp) last_timestamp FROM unique_by_origin WHERE entity='positionChanges' AND account IS NOT NULL GROUP BY origin,protocol,account ORDER BY position_change_records DESC,account LIMIT 20;",
            "reference_acquisition_overlap": "SELECT entity,source_identity,count(DISTINCT origin) origins FROM unique_by_origin GROUP BY entity,source_identity HAVING count(DISTINCT origin)>1 ORDER BY entity,source_identity LIMIT 20;",
        }
        candidate_path = root / "derived/reference_evidence/gate_candidates.parquet"
        oracle_path = root / "tables/reference_evidence/oracle_observations.parquet"
        if reference_ready and candidate_path.exists() and oracle_path.exists():
            examples["candidate_preceding_oracle"] = f"""SELECT c.decision_id,c.decision_asset,c.information_cutoff_timestamp,
        o.block_timestamp oracle_block_timestamp,c.information_cutoff_timestamp-o.block_timestamp age_seconds,
        o.min_price_usd,o.max_price_usd,o.source_id oracle_source_id
    FROM read_parquet({literal(candidate_path)}) c
    LEFT JOIN LATERAL (
        SELECT * FROM read_parquet({literal(oracle_path)}) p
        WHERE lower(p.token)=lower(c.index_token) AND p.block_timestamp<c.information_cutoff_timestamp
        ORDER BY p.block_timestamp DESC,p.onchain_observation_block DESC,p.transaction_index DESC,p.log_index DESC LIMIT 1
    ) o ON true ORDER BY c.information_cutoff_timestamp;"""
        example_results = {name: query(connection, sql) for name, sql in examples.items()}
        # Release the first session and its spill before exercising a second one.
        connection.close()
        fresh_sizes = filesystem_sizes(root)
        spill_limit = min(spill_limit, spill_cap_bytes(config, shutil.disk_usage(root), fresh_sizes.get("dataset_logical_bytes", 0)))
        setup_sql[2] = "SET max_temp_directory_size = " + literal(str(spill_limit) + "B")
        resources["replay_max_temp_bytes"] = spill_limit
        # Test the standalone setup too; users need no Python-registered tables.
        independent = duckdb.connect()
        for sql in setup_sql:
            independent.execute(sql)
        assert {name: query(independent, sql) for name, sql in examples.items()} == example_results
        independent.close()
        # A small CSV is deliberate inspection output, never a duplicated bulk export.
        export_rows = example_results.get("candidate_preceding_oracle", example_results["account_inventory"])[:20]
        verification = read_json(root / "reports/offline-verification.json", {})
        summary = {"report_started_at_utc": began, "report_finished_at_utc": datetime.now(timezone.utc).isoformat(),
                   "report_query_resources": resources,
                   "scope": "snapshot of atomically committed checkpoints; active collector may have advanced",
                   "reference_preparation_status": reference_manifest.get("status", "not_prepared"),
                   "full_research_dataset_complete": False, "task_status_counts": dict(status_counts),
                   "requested_task_count": len(tasks), "committed_parquet_parts": len(committed),
                   "source_summary": source_summary, "combined_unique_source_summary": combined,
                   "monthly_indexer_count_observations": inventory_counts,
                   "overlap_reference_and_acquisition": overlap, "independent_reference_eligibility": independent_counts,
                   "independent_reference_v1_eligibility": v1_eligibility,
                   "reference_v1_counts": v1_counts,
                   "reference_v1_checks_performed": reference_v1_manifest.get("checks_performed_this_run", []),
                   "acquired_preparation": {key: acquired_manifest.get(key) for key in ("status", "generation", "counts", "source_counts", "limitations")},
                   "acquired_v1_preparation": {key: acquired_v1_manifest.get(key) for key in ("status", "generation", "counts", "source_counts", "row_eligibility_counts", "limitations")},
                   "new_acquisition_reconstruction_eligibility": {flag: False for flag in FLAGS if flag != "complete_indexed_extraction"},
                   "ignored_incomplete_journal_tail": related_partial or journal_partial,
                   "last_separate_offline_verification": verification,
                   "report_query_results": {name: len(rows) for name, rows in example_results.items()},
                   "budget": budget}
        body = parquet_bytes(coverage)
        save(root, "reports/coverage.parquet", body, config, sizes["dataset_logical_bytes"])
        assert pq.read_metadata(root / "reports/coverage.parquet").num_rows == len(coverage)
        save(root, "reports/gaps.csv", csv_bytes(gaps), config, sizes["dataset_logical_bytes"])
        save(root, "reports/source-counts.csv", csv_bytes(source_summary), config, sizes["dataset_logical_bytes"])
        save(root, "reports/inspection-sample.csv", csv_bytes(export_rows), config, sizes["dataset_logical_bytes"])
        save(root, "reports/query-examples.json", (json.dumps({"queries": examples, "results": example_results}, indent=2) + "\n").encode(), config, sizes["dataset_logical_bytes"])
        save(root, "reports/query-setup.sql", (";\n\n".join(setup_sql) + ";\n").encode(), config, sizes["dataset_logical_bytes"])
        save(root, "reports/data-dictionary.json", (json.dumps([{key: value for key, value in item.items() if key != "view_sql"} for item in dictionary], indent=2) + "\n").encode(), config, sizes["dataset_logical_bytes"])
        save(root, "reports/coverage-summary.json", (json.dumps(summary, indent=2) + "\n").encode(), config, sizes["dataset_logical_bytes"])
        write_markdown(root, config, sizes, summary, examples, coverage)
        return summary
    finally:
        connection.close()
        if independent is not None:
            independent.close()


def write_markdown(root, config, sizes, summary, examples, coverage):
    budget = summary["budget"]
    lines = ["# Measured storage and acquisition budget", "", f"Snapshot started {summary['report_started_at_utc']}.", "",
             "| Measurement | Value |", "|---|---:|"]
    for label, key in [("Dataset logical bytes (includes frozen evidence, Python environment and work)", "dataset_logical_bytes"),
                       ("Dataset allocated bytes", "dataset_allocated_bytes"), ("Volume currently free bytes", "volume_free_bytes"),
                       ("Required reserve bytes", "reserve_bytes"), ("Current total dataset allowance bytes", "dataset_allowance_bytes"),
                       ("Compressed acquisition raw bytes including failures", "compressed_acquisition_raw_bytes"),
                       ("All Parquet bytes", "all_parquet_bytes"), ("Transferred response bytes in collector journal", "transferred_response_bytes"),
                       ("Successful finished requests", "successful_request_attempts"), ("Failed finished requests", "failed_request_attempts"),
                       ("Current temporary/spill bytes", "temporary_bytes_at_scan")]:
        lines.append(f"| {label} | {budget.get(key, 0):,} |")
    lines += ["", "Peak temporary occupancy is unknown: the existing collector records a current scan, not a continuous high-water mark. "
              "Full dataset size and remaining duration remain unknown because untouched intervals have no measured counts. "
              "Neither the 1.5 TB ceiling nor historical convenience-sample payload estimates are size forecasts.", "",
              "| Version/entity | Nonempty pages | Dates | Rows | Raw bytes/row | Parquet bytes/row | Request rows/s |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for row in budget["by_entity"]:
        lines.append(f"| {row['protocol']}/{row['entity']} | {row['nonempty_pages']} | {row['sampled_dates']} | {row['rows']} | "
                     f"{row['compressed_raw_bytes_per_row']:.2f} | {row['parquet_bytes_per_row']:.2f} | {row['request_rows_per_second']:.2f} |")
    lines += ["", "Request rows/s excludes pacing, failed requests, conversion and queue delays. The cumulative collector active time "
              "and completed-request rate are recorded separately in coverage-summary.json. Measurements exclude earlier handoff and "
              "preflight HTTP ledgers; their files still count toward local disk occupancy. This report makes no paid-provider calls.", "",
              "Low/base/high retained-byte calculations are emitted only for at least ten nonempty pages across three dates and "
              "only for remaining rows with observed indexer counts. They use minimum/median/maximum measured compressed-raw-plus-Parquet "
              "bytes per row, are descriptive ranges rather than confidence limits, and omit unknown intervals. "
              "The underlying values and explicit null full-population forecasts are in coverage-summary.json.", ""]
    save(root, "reports/budget.md", "\n".join(lines).encode(), config, sizes["dataset_logical_bytes"])
    lines = ["# Coverage, validation and eligibility", "", f"Snapshot started {summary['report_started_at_utc']}.", "",
             f"The durable queue contains {summary['requested_task_count']:,} tasks and {summary['committed_parquet_parts']:,} committed Parquet parts. "
             f"Statuses: {json.dumps(summary['task_status_counts'], sort_keys=True)}. "
             "This is a partial dataset. A completed empty query is recorded as observed empty, while pending, deferred and "
             "failed intervals remain distinct in coverage.parquet and gaps.csv.", "",
             "Each row-count summary deduplicates source-qualified identities before counting. Reference provenance and newly acquired "
             "provenance remain separate; overlap is separately counted and removed in combined totals. Different entities, such as "
             "tradeActions, positionChanges, orders and fees, describe different records and must not be added as a number of trades. "
             "Execution counts are separate for OrderExecuted records and position-change records, since early indexed tradeActions can omit executions. "
             "Accounts are addresses, and per-month/account counts cannot be summed into a distinct population.", "",
             "| Origin | Version/entity | Unique source rows | Accounts | Order keys | OrderExecuted records | Position execution records |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for row in summary["source_summary"]:
        lines.append(f"| {row['origin']} | {row['protocol']}/{row['entity']} | {row['unique_source_records']} | {row['distinct_accounts']} | "
                     f"{row['distinct_order_keys']} | {row['observed_order_execution_records']} | {row['observed_position_execution_records']} |")
    lines += ["", "## Independent reference eligibility", "", "| Dimension | Verified count | Meaning |", "|---|---:|---|"]
    for flag, value in summary["independent_reference_eligibility"].items():
        lines.append(f"| {flag} | {value['count']} | {value['unit']} |")
    if summary["reference_v1_counts"]:
        lines += ["", "## Separate V1 reference eligibility", "",
                  f"The V1 preparation preserved {summary['reference_v1_counts'].get('unique_native_vault_logs', 0):,} unique native Vault logs "
                  f"and {summary['reference_v1_counts'].get('audited_lifecycles', 0)} selected lifecycles. "
                  "It retained native log order and exact matching-header timestamps where available. Missing timestamps remain null. "
                  "The 81 ordinary-close USD identities and one complete liquidation have different accounting interpretations; "
                  "ten additional liquidation observations have unresolved openings. These are selected position results, not complete V1 account equity.", "",
                  "| Dimension | Verified count | Meaning |", "|---|---:|---|"]
        for flag, value in summary["independent_reference_v1_eligibility"].items():
            lines.append(f"| {flag} | {value['count']} | {value['unit']} |")
        lines += ["", "V1 preparation checks performed: " + "; ".join(summary["reference_v1_checks_performed"]) + "."]
    if summary["acquired_preparation"].get("status"):
        lines += ["", "## Tentative preparation of newly acquired V2 data", "",
                  f"Generation `{summary['acquired_preparation']['generation']}` reports "
                  f"`{json.dumps(summary['acquired_preparation']['counts'], sort_keys=True)}`. "
                  "These tables combine source-deduplicated V2 records with preserved reference evidence. They retain local state observations, "
                  "split fragments at missing intervals or unresolved native ties, and never treat the first sampled-day increase as a proven flat account. "
                  "Potential order-group candidates remain separate from execution-part outcomes and are not a usable training count. "
                  "The generation manifest and per-row coverage/anchoring flags determine the narrower supported analyses."]
    reference_text = ("All 6,071 reference candles, including six documented conventional-screen flags, remain available. "
                      "Five open reference lifecycles remain censored. Seven selected candidates preserve pre-submission inputs separately from outcomes. "
                      "Known chart/oracle observations and actual charges support narrower analyses without certifying a continuous contract margin buffer."
                      if summary["reference_preparation_status"] == "complete_selected_reference_slice" else
                      "No completed reference-preparation manifest was included in this snapshot; reference eligibility and joins are unavailable.")
    lines += ["", "The new acquisition records inherit only the completed-query extraction status explicitly present in their checkpoints. "
              "They have not been declared reconstructed positions, complete account portfolios, usable continuous price paths, complete rule/cost histories, "
              "reconciled account equity, or adequately followed-up outcomes. Unknown timestamps on V1 logs/related entities stay unknown; "
              "requested calendar partitions are not substituted for native event time.", "",
              reference_text, "",
              "## Checks actually performed", "",
              "This report reads only Parquet parts named in its checkpoint snapshot, deduplicates source identities, exercises each saved DuckDB query, "
              "and verifies the written coverage row count. It does not re-download or re-hash every raw page. "
              f"The last separate offline verifier result is `{json.dumps(summary['last_separate_offline_verification'], sort_keys=True)}`. "
              "Its row/page totals describe that verifier's timestamp and may precede this report. Run the collector's offline verify command for fresh raw hashes, "
              "cursor/count checks and deterministic conversion checks. The reference module's focused tests cover exact uint256/null round trips, "
              "native close/reopen ties, incomplete-candle leakage, censoring and restart reproducibility.", "",
              f"Saved query result counts: `{json.dumps(summary['report_query_results'], sort_keys=True)}`. "
              "query-examples.json contains the exact exercised statements and results; inspection-sample.csv is a small export. "
              "The reporter leaves progress.json and acquisition checkpoints unchanged.", "",
             "Native V1 tentative preparation: `" + json.dumps(summary.get("acquired_v1_preparation", {}), sort_keys=True) + "`. "
             "These rows combine reference and committed acquisition with source deduplication. Emitted predelete size, supported postdelete zero, "
             "matched-header time and individual eligibility dimensions remain separate. Contract-action candidates have no reconstructed router-request cutoff.", ""]
    save(root, "reports/validation.md", "\n".join(lines).encode(), config, sizes["dataset_logical_bytes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--reference-root", type=Path)
    args = parser.parse_args()
    result = report(args.data_root, args.reference_root)
    print(json.dumps({"report_started_at_utc": result["report_started_at_utc"],
                      "task_status_counts": result["task_status_counts"],
                      "committed_parquet_parts": result["committed_parquet_parts"],
                      "overlap_reference_and_acquisition": result["overlap_reference_and_acquisition"]}, indent=2))


if __name__ == "__main__":
    main()
