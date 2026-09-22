"""Offline, tentative V1 position preparation from committed native Vault pages.

The caller holds the destination lock. No imports acquire data or write files.
Native events, emitted state, router-request eligibility and account capital are
separate concepts. Source hashes are checked before any derived output is written.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import re
import shutil

import gmx_local_acquired_prepare as shared
import gmx_local_headers as headers
import gmx_local_v1 as v1

VAULT_SOURCE_SHA256 = "1941a8affb65bfce6bfeb80e8c761b90f0882a43cb97cdda9b4b39447446a924"
FIELDS = {
    "transaction_hash": ("transactionHash", "VARCHAR"), "block_hash": ("blockHash", "VARCHAR"),
    "block_number": ("blockNumber", "BIGINT"), "transaction_index": ("transactionIndex", "BIGINT"),
    "log_index": ("logIndex", "BIGINT"), "contract": ("contract", "VARCHAR"),
    "position_key": ("key", "VARCHAR"), "event_name": ("event_name", "VARCHAR"),
    "account": ("account", "VARCHAR"), "index_token": ("indexToken", "VARCHAR"),
    "collateral_token": ("collateralToken", "VARCHAR"), "is_long": ("isLong", "BOOLEAN"),
    "abi_status": ("abi_status", "VARCHAR"), "data_raw": ("data_raw", "VARCHAR"),
    "emitted_size_usd_raw": ("size", "VARCHAR"), "emitted_collateral_usd_raw": ("collateral", "VARCHAR"),
    "emitted_average_price_raw": ("averagePrice", "VARCHAR"), "emitted_entry_funding_rate_raw": ("entryFundingRate", "VARCHAR"),
    "emitted_reserve_amount_raw": ("reserveAmount", "VARCHAR"), "emitted_realised_pnl_usd_raw": ("realisedPnl", "VARCHAR"),
    "emitted_size_delta_usd_raw": ("sizeDelta", "VARCHAR"), "emitted_collateral_delta_usd_raw": ("collateralDelta", "VARCHAR"),
    "emitted_price_raw": ("price", "VARCHAR"), "emitted_margin_fee_usd_raw": ("fee", "VARCHAR"),
    "emitted_liquidation_mark_price_raw": ("markPrice", "VARCHAR"),
    "emitted_pnl_delta_usd_raw": ("delta", "VARCHAR"), "emitted_pnl_has_profit": ("hasProfit", "BOOLEAN"),
    "audited_lifecycle_id": ("audited_lifecycle_id", "VARCHAR"),
}
STATE_FIELDS = ("size_usd", "collateral_usd", "average_price", "entry_funding_rate", "reserve_amount", "realised_pnl_usd")
TERMINALS = {"ClosePosition", "LiquidatePosition"}
FLAGS = {"reconstructed_defined_account_exposure": False, "supported_market_price_path": False,
         "supported_historical_rules_costs": False, "reconciled_account_capital_cashflows": False,
         "historical_bytecode_at_event_verified": False, "full_experiment_ready": False}


def file_hash(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def normalized_id(value):
    return re.sub(r"^(rpc_logs|graph):", "", value) if value else None


class Inputs:
    def __init__(self, store, tasks):
        import pyarrow.parquet as pq
        self.root = Path(store.root).resolve()
        self.parts, self.header_rows, self.ranges, self.reference_sources = [], [], [], []
        self.opening_anchors = set()
        self.checked = {}
        self.source_semantics_verified = False
        for task in tasks:
            if (task.get("protocol"), task.get("entity")) not in {("v1", "vaultLogs"), ("chain", "blockHeaders")}:
                continue
            cp = shared.read_json(self.root / store.checkpoint_path(task), {})
            for page in cp.get("pages", []):
                raw = self.check(page["raw_ref"], page.get("raw_sha256"))
                parts = page.get("parquet_parts") or ([{"path": page["parquet_ref"], "sha256": page.get("parquet_sha256"), "rows": page["rows"]}] if page.get("parquet_ref") else [])
                for part in parts:
                    path = self.check(part["path"], part.get("sha256"))
                    if pq.ParquetFile(path).metadata.num_rows != part["rows"]:
                        raise ValueError("Committed V1/header row count differs: " + part["path"])
                    if task["entity"] == "vaultLogs":
                        self.parts.append({"path": str(path), "sha256": part["sha256"], "rows": part["rows"],
                                           "origin": "acquisition", "raw_ref": page["raw_ref"], "raw_sha256": page["raw_sha256"],
                                           "task_id": task["id"]})
                if task["entity"] == "blockHeaders":
                    envelope = json.loads(gzip.decompress(raw.read_bytes()))
                    if not envelope.get("success") or shared.digest(envelope["body"].encode()) != envelope["body_sha256"]:
                        raise ValueError("Committed header response body failed its checksum")
                    for row in headers.parse(task, json.loads(envelope["body"])):
                        self.header_rows.append({"block_number": row["block_number"], "block_hash": row["block_hash"],
                                                 "timestamp": row["timestamp"], "source_ref": page["raw_ref"],
                                                 "source_sha256": page["raw_sha256"], "origin": "acquisition"})
                elif task.get("address", "").lower() == v1.VAULT and not task.get("topics"):
                    if page.get("from_block") is not None and page.get("to_block_exclusive") is not None:
                        self.ranges.append((page["from_block"], page["to_block_exclusive"]))
        manifest_path = self.root / "manifests/reference-v1-preparation.json"
        manifest = shared.read_json(manifest_path, {})
        self.reference_manifest_sha256 = file_hash(manifest_path) if manifest_path.exists() else None
        if manifest.get("status") == "complete_selected_reference_preparation":
            for source in manifest["sources"]:
                self.check(source["path"], source["sha256"])
                self.reference_sources.append(source)
                if source["path"].endswith("/evidence/Vault-verified.sol"):
                    self.source_semantics_verified = source["sha256"] == VAULT_SOURCE_SHA256
                    self.source_code_ref = source["path"]
                match = re.search(r"/evidence/logs-(\d+)-(\d+)\.response\.json$", source["path"])
                if match:
                    self.ranges.append((int(match[1]), int(match[2]) + 1))
            for relative in ("tables/reference_v1/vault_events.parquet", "tables/reference_v1/block_headers.parquet",
                             "derived/reference_v1/position_opening_anchors.parquet"):
                meta = manifest["files"][relative]
                path = self.check(relative, meta["sha256"])
                if pq.ParquetFile(path).metadata.num_rows != meta["rows"]:
                    raise ValueError("Reference table count changed: " + relative)
                if relative.endswith("vault_events.parquet"):
                    self.parts.append({"path": str(path), "sha256": meta["sha256"], "rows": meta["rows"], "origin": "reference",
                                       "raw_ref": relative, "raw_sha256": meta["sha256"], "task_id": None})
                elif relative.endswith("block_headers.parquet"):
                    for row in pq.ParquetFile(path).read().to_pylist():
                        raw_path = self.check(row["source_ref"], row["source_sha256"])
                        result = json.loads(raw_path.read_text())[row["source_row_index"]]["result"]
                        if (int(result["number"], 16), result["hash"].lower(), int(result["timestamp"], 16)) != (row["block_number"], row["block_hash"], row["timestamp"]):
                            raise ValueError("Reference header fields disagree with retained raw header")
                        self.header_rows.append({key: row[key] for key in ("block_number", "block_hash", "timestamp", "source_ref", "source_sha256", "origin")})
                else:
                    self.opening_anchors.update(normalized_id(row["anchor_source_id"]) for row in pq.ParquetFile(path).read().to_pylist())
        self.ranges = shared.merged(self.ranges)
        self.parts.sort(key=lambda item: (item["path"], item["task_id"] or ""))
        self.bad_blocks = []

    def check(self, relative, expected):
        path = (self.root / relative).resolve()
        path.relative_to(self.root)
        if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
            raise ValueError("Missing valid committed checksum: " + relative)
        if str(path) not in self.checked:
            self.checked[str(path)] = file_hash(path)
        if self.checked[str(path)] != expected:
            raise ValueError("Retained evidence checksum mismatch: " + relative)
        return path

    def covered(self, first, last):
        lo, hi = first["block_number"], last["block_number"] + 1
        bad = bisect_left(self.bad_blocks, lo)
        if bad < len(self.bad_blocks) and self.bad_blocks[bad] < hi:
            return False
        if shared.covers(self.ranges, lo, hi):
            return True
        return bool(first.get("audited_lifecycle_id") and first["audited_lifecycle_id"] == last.get("audited_lifecycle_id")
                    and first["has_reference"] and last["has_reference"])


class Writer(shared.Writer):
    def __init__(self, store, generation):
        super().__init__(store, generation)
        self.eligibility_counts = defaultdict(Counter)

    def emit(self, name, row):
        for flag in ("complete_indexed_extraction", "reconstructed_position_state", "reconstructed_defined_account_exposure",
                     "supported_market_price_path", "supported_historical_rules_costs", "reconciled_account_capital_cashflows", "adequate_outcome_followup"):
            if flag in row:
                self.eligibility_counts[name][flag] += int(row[flag] is True)
        super().emit(name, row)

    def flush(self, name):
        import pyarrow as pa
        import pyarrow.parquet as pq
        rows = self.buffers[name]
        if not rows:
            return
        path = f"derived/acquired_v1/generation={self.generation}/{name}/part-{len(self.parts[name]):06d}.parquet"
        arrays = {}
        for key in sorted({key for row in rows for key in row}):
            values = [row.get(key) for row in rows]
            dtype = pa.bool_() if key in ("is_long", "emitted_pnl_has_profit", "position_liquidated") else pa.int64() if key.endswith(("_timestamp", "_block_number", "_transaction_index", "_log_index")) or key in ("timestamp", "block_number", "transaction_index", "log_index") else None
            arrays[key] = pa.array(values, type=dtype or (pa.string() if not any(value is not None for value in values) else None))
        buffer = pa.BufferOutputStream()
        pq.write_table(pa.table(arrays), buffer, compression="zstd")
        body = buffer.getvalue().to_pybytes()
        self.store.write_bytes(path, body, immutable=True)
        self.parts[name].append({"path": path, "rows": len(rows), "sha256": shared.digest(body), "bytes": len(body)})
        rows.clear()


def source_view(connection, inputs):
    """One scan per origin with native identities independent of provenance."""
    statements = []
    for origin in ("acquisition", "reference"):
        paths = sorted({part["path"] for part in inputs.parts if part["origin"] == origin})
        if not paths:
            continue
        source = "read_parquet([" + ",".join(map(shared.literal, paths)) + "],union_by_name=true,hive_partitioning=false,filename=true)"
        schema = dict((row[0], row[1]) for row in connection.execute("DESCRIBE SELECT * FROM " + source).fetchall())
        expressions = []
        for name, (field, dtype) in FIELDS.items():
            value = f'TRY_CAST("{field}" AS {dtype})' if field in schema else f"CAST(NULL AS {dtype})"
            if name in ("transaction_hash", "block_hash", "contract", "position_key", "account", "index_token", "collateral_token"):
                value = "lower(" + value + ")"
            expressions.append(value + " AS " + name)
        topics = 'to_json(topics_raw)' if schema.get("topics_raw", "").endswith("[]") else 'CAST(topics_raw AS VARCHAR)'
        expressions += [topics + " topics_json", "filename part_path", shared.literal(origin) + " origin",
                        ('source_ref' if 'source_ref' in schema else 'CAST(NULL AS VARCHAR)') + ' row_source_ref',
                        ('source_sha256' if 'source_sha256' in schema else 'CAST(NULL AS VARCHAR)') + ' row_source_sha256']
        statements.append("SELECT " + ",".join(expressions) + " FROM " + source)
    if not statements:
        return False
    connection.execute("CREATE TEMP TABLE source_rows AS SELECT *,concat('42161:v1:vaultLogs:',transaction_hash,':',log_index) source_identity FROM (" + " UNION ALL ".join(statements) + ")")
    required = "contract<>" + shared.literal(v1.VAULT) + " OR transaction_hash IS NULL OR block_hash IS NULL OR block_number IS NULL OR transaction_index IS NULL OR log_index IS NULL"
    if connection.execute("SELECT count(*) FROM source_rows WHERE " + required).fetchone()[0]:
        raise ValueError("V1 native event source has absent order fields or a foreign Vault address")
    critical = [name for name in FIELDS if name != "audited_lifecycle_id"] + ["topics_json"]
    aggregates = [f'first("{name}" ORDER BY origin DESC,part_path) FILTER(WHERE "{name}" IS NOT NULL) "{name}"' for name in [*FIELDS, "topics_json"]]
    aggregates += ["bool_or(origin='reference') has_reference", "bool_or(origin='acquisition') has_acquisition",
                   "(" + " OR ".join(f'count(DISTINCT "{name}")>1' for name in critical) + ") source_conflict",
                   "to_json(list_sort(list(DISTINCT concat(origin,':',part_path)))) source_part_references_json",
                   "to_json(list_sort(list(DISTINCT row_source_ref))) raw_source_references_json"]
    connection.execute("CREATE TEMP TABLE deduplicated AS SELECT source_identity," + ",".join(aggregates) + " FROM source_rows GROUP BY source_identity")
    connection.execute("CREATE TEMP TABLE events AS SELECT *,count(*) OVER(PARTITION BY block_number,transaction_index,log_index)>1 native_order_collision,count(DISTINCT block_hash) OVER(PARTITION BY block_number)>1 native_block_hash_conflict FROM deduplicated")
    inputs.bad_blocks = [row[0] for row in connection.execute("SELECT DISTINCT block_number FROM events WHERE source_conflict OR native_order_collision OR native_block_hash_conflict OR abi_status<>'matched-retained-historical-signature' ORDER BY block_number").fetchall()]
    return True


def endpoint(row, prefix):
    return {prefix + "source_identity": row["source_identity"], prefix + "block_number": row["block_number"],
            prefix + "transaction_index": row["transaction_index"], prefix + "log_index": row["log_index"],
            prefix + "timestamp": row.get("timestamp")}


def prepare_key(rows, inputs, writer):
    """Native-key stream; state never migrates between reusable-key lifecycles."""
    identities = {(row["account"], row["index_token"], row["collateral_token"], row["is_long"]) for row in rows
                  if all(row[field] is not None for field in ("account", "index_token", "collateral_token", "is_long"))}
    identity = next(iter(identities)) if len(identities) == 1 else (None, None, None, None)
    base = dict(zip(("account", "index_token", "collateral_token", "is_long"), identity))
    base.update(protocol_version="v1", contract=v1.VAULT, position_key=rows[0]["position_key"],
                decision_asset=next((asset for asset, token in v1.TOKENS.items() if token == identity[1]), None))
    identity_conflict = len(identities) > 1
    writer.emit("position_identities", {**base, "observed_identity_count": len(identities), "identity_conflict": identity_conflict,
                                       "key_hash_independently_recomputed": False, "identity_source_ids_json": shared.canonical(sorted(row["source_identity"] for row in rows if row["account"])), **FLAGS})
    current, previous, held, pending = None, None, None, None

    def finish(reason):
        nonlocal current
        if current is None:
            return
        candidates = current.pop("_candidates")
        last = current.pop("_last")
        current.update(fragment_end_reason=reason, adequate_outcome_followup=bool(current["opening_anchored"] and current["terminal_zero_supported"]),
                       observed_or_censored="observed_terminal" if current["terminal_event_observed"] else "censored_fragment")
        writer.emit("tentative_lifecycles", current)
        for candidate_id in candidates:
            writer.emit("observed_outcomes", {"candidate_id": candidate_id, "fragment_id": current["fragment_id"],
                        **endpoint(last, "last_observed_"), "terminal_event_observed": current["terminal_event_observed"],
                        "terminal_zero_supported": current["terminal_zero_supported"], "position_liquidated": current["position_liquidated"],
                        "opening_anchored": current["opening_anchored"], "observed_or_censored": current["observed_or_censored"],
                        "adequate_outcome_followup": current["adequate_outcome_followup"], "fixed_horizon_outcome": False,
                        "counterfactual_outcome": None, "account_equity_outcome": None,
                        "definition": "retained native terminal under observed protocol activity; otherwise censored", **FLAGS})
        current = None

    def abandon_pending(reason):
        nonlocal pending
        if pending and pending.get("candidate_id"):
            writer.emit("observed_outcomes", {"candidate_id": pending["candidate_id"], "fragment_id": None,
                        **endpoint(pending, "last_observed_"), "terminal_event_observed": False, "terminal_zero_supported": False,
                        "position_liquidated": None, "opening_anchored": False, "adequate_outcome_followup": False,
                        "observed_or_censored": "censored_unpaired_action", "fixed_horizon_outcome": False,
                        "counterfactual_outcome": None, "account_equity_outcome": None,
                        "definition": reason, **FLAGS})
        pending = None

    for row in rows:
        name = row["event_name"]
        safe = not row["source_conflict"] and not row["native_order_collision"] and not row["native_block_hash_conflict"] and not identity_conflict and row["abi_status"] == "matched-retained-historical-signature"
        row.update(timestamp=row.get("timestamp"), **{key: value for key, value in base.items() if key not in ("account", "index_token", "collateral_token", "is_long")})
        event = {**row, **{key: row[key] if row[key] is not None else base[key] for key in ("account", "index_token", "collateral_token", "is_long")},
                 "identity_from_key_history": row["account"] is None, "key_identity_conflict": identity_conflict,
                 "native_event_order_supported": safe, "historical_publication_available_at": None, **FLAGS}
        writer.emit("position_events", event)
        if held:
            covered = safe and inputs.covered(held, row)
            writer.emit("position_holding_intervals", {**base, **endpoint(held, "start_"), **endpoint(row, "end_"),
                        "fragment_id": held["fragment_id"], **{"held_" + field + "_raw": held["post_" + field + "_raw"] for field in STATE_FIELDS},
                        "complete_native_query_interval": covered, "reconstructed_position_state": covered,
                        "timestamps_both_verified": held.get("timestamp") is not None and row.get("timestamp") is not None,
                        "censored_at_collection_boundary": False, "end_boundary_kind": "next_retained_key_event",
                        "interval_definition": "after emitted state snapshot until before next retained key event; no internal call trace", **FLAGS})
            held = None
        if not safe:
            finish("censored_at_conflicting_source_or_native_order")
            abandon_pending("unsafe following source or event order")
            previous = None
            continue
        if name in ("IncreasePosition", "DecreasePosition"):
            abandon_pending("missing uniquely linked following state emission")
            pending = row
            if name == "IncreasePosition" and int(row["emitted_size_delta_usd_raw"] or "0") > 0:
                row["candidate_id"] = "42161:v1:potential-increase:" + row["source_identity"]
                writer.emit("candidate_inventory", {**base, "candidate_id": row["candidate_id"], **endpoint(row, "contract_action_"),
                            "candidate_scope": "observed executed Vault increase; router request and amendments not reconstructed",
                            "has_reference": row["has_reference"], "has_acquisition": row["has_acquisition"],
                            "request_information_cutoff_timestamp": None, "request_time_known": False,
                            "request_prestate_supported": False, "native_contract_action_order_supported": True,
                            "complete_indexed_extraction": False, "reconstructed_position_state": False,
                            "adequate_outcome_followup": False, **FLAGS})
            continue
        if name not in {"UpdatePosition", *TERMINALS}:
            continue
        terminal = name in TERMINALS
        pair = pending if pending and pending["transaction_hash"] == row["transaction_hash"] and row["log_index"] == pending["log_index"] + 1 and ((name == "ClosePosition" and pending["event_name"] == "DecreasePosition") or name == "UpdatePosition") else None
        if pending and not pair:
            abandon_pending("state emission is not uniquely paired to the pending contract action")
        post_supported = inputs.source_semantics_verified or not terminal
        after = "0" if terminal and post_supported else row["emitted_size_usd_raw"] if not terminal else None
        state = {**base, **endpoint(row, ""), "block_hash": row["block_hash"], "event_name": name,
                 **{key: row.get(key) for key in FIELDS if key.startswith("emitted_")},
                 **{"post_" + field + "_raw": "0" if terminal and post_supported else row.get("emitted_" + field + "_raw") if not terminal else None for field in STATE_FIELDS},
                 "has_reference": row["has_reference"], "has_acquisition": row["has_acquisition"],
                 "source_part_references_json": row.get("source_part_references_json"), "raw_source_references_json": row.get("raw_source_references_json"),
                 "poststate_supported": post_supported, "reconstructed_position_state": post_supported, "emitted_stored_state_is_predelete": terminal,
                 "terminal_zero_supported": terminal and post_supported, "retained_source_terminal_semantics_verified": inputs.source_semantics_verified,
                 "source_semantics_sha256": VAULT_SOURCE_SHA256 if inputs.source_semantics_verified else None,
                 "paired_action_source_identity": pair["source_identity"] if pair else None,
                 "entry_funding_rate_is_emitted_raw_accumulator": row["emitted_entry_funding_rate_raw"] is not None,
                 "poststate_effective_boundary": "after closing operation deletes position; emitted stored fields are earlier" if terminal else "emitted UpdatePosition snapshot",
                 "preceding_size_residual_usd_raw": None, "complete_preceding_native_interval": False,
                 "emitted_state_is_account_equity": False, "native_event_order_supported": True, **FLAGS}
        covered = previous is not None and inputs.covered(previous, row)
        residual = None
        if covered and previous.get("post_size_usd_raw") is not None and after is not None:
            if pair:
                before = int(previous["post_size_usd_raw"])
                delta = int(pair["emitted_size_delta_usd_raw"])
                expected = before + delta if pair["event_name"] == "IncreasePosition" else before - delta
                residual = int(after) - expected
            elif name == "LiquidatePosition":
                residual = int(row["emitted_size_usd_raw"]) - int(previous["post_size_usd_raw"])
        state["preceding_size_residual_usd_raw"] = str(residual) if residual is not None else None
        state["complete_preceding_native_interval"] = covered
        if current and (not covered or residual not in (None, 0)):
            finish("censored_at_missing_native_interval" if not covered else "censored_at_size_transition_mismatch")
        apparent_open = bool(pair and pair["event_name"] == "IncreasePosition" and after is not None and after != "0" and after == pair["emitted_size_delta_usd_raw"])
        anchored = bool(apparent_open and (row["source_identity"] in inputs.opening_anchors or covered and previous.get("terminal_zero_supported") and residual == 0))
        if current is None:
            current = {**base, "fragment_id": "42161:v1:fragment:" + (pair or row)["source_identity"],
                       **endpoint(pair or row, "first_"), "opening_anchored": anchored,
                       "apparent_opening_from_local_delta": apparent_open, "carry_in_state_unresolved": not anchored,
                       "opening_basis": "verified reference or covered prior terminal zero" if anchored else "partial history; sampled first event never implies flat account",
                       "terminal_event_observed": False, "terminal_zero_supported": False, "position_liquidated": None,
                       "source_state_observations": 0, "_candidates": [], **FLAGS}
        if pair and pair.get("candidate_id"):
            current["_candidates"].append(pair["candidate_id"])
        current.update(**endpoint(row, "last_"), terminal_event_observed=terminal,
                       terminal_zero_supported=terminal and post_supported, position_liquidated=True if name == "LiquidatePosition" else None,
                       _last=row)
        current["source_state_observations"] += 1
        state["fragment_id"] = current["fragment_id"]
        writer.emit("position_state_observations", state)
        previous = {**row, **state}
        if after is not None and int(after) > 0:
            held = previous
        pending = None
        if terminal:
            finish("observed_terminal" if post_supported else "terminal_observed_zero_state_unverified")
    if held:
        end = next((hi for lo, hi in inputs.ranges if lo <= held["block_number"] < hi), held["block_number"])
        bad = bisect_left(inputs.bad_blocks, held["block_number"])
        if bad < len(inputs.bad_blocks):
            end = min(end, inputs.bad_blocks[bad])
        if end > held["block_number"]:
            writer.emit("position_holding_intervals", {**base, **endpoint(held, "start_"),
                        "end_source_identity": None, "end_block_number": end, "end_transaction_index": None,
                        "end_log_index": None, "end_timestamp": None, "fragment_id": held["fragment_id"],
                        **{"held_" + field + "_raw": held["post_" + field + "_raw"] for field in STATE_FIELDS},
                        "complete_native_query_interval": True, "reconstructed_position_state": True,
                        "timestamps_both_verified": False, "censored_at_collection_boundary": True,
                        "end_boundary_kind": "exclusive_collected_block_boundary",
                        "interval_definition": "last emitted snapshot through retained full-Vault query boundary; future terminal censored", **FLAGS})
    finish("censored_at_last_collected_state")
    abandon_pending("missing uniquely linked following state emission")


def prepare_v1_acquired(store, tasks):
    """Verify inputs, derive one bounded-memory native-key stream, commit manifest last."""
    import duckdb
    import pyarrow as pa
    from gmx_local_store import disk_usage

    store.guard(32 * 1024**2)
    config = dict(store.config)
    allowance = getattr(store, "allowance", None)
    if allowance is not None:
        config["maximum_dataset_bytes"] = min(config["maximum_dataset_bytes"], allowance)
    spill_limit = shared.spill_cap_bytes(config, shutil.disk_usage(store.root), disk_usage(store.root)[0])
    inputs = Inputs(store, tasks)
    fingerprint = {"implementation_sha256": file_hash(__file__), "shared_implementation_sha256": file_hash(shared.__file__),
                   "adapter_sha256": file_hash(v1.__file__), "header_adapter_sha256": file_hash(headers.__file__), "parts": inputs.parts,
                   "raw_hashes": sorted(inputs.checked.items()), "reference_manifest_sha256": inputs.reference_manifest_sha256,
                   "complete_native_block_ranges": inputs.ranges}
    generation = shared.digest(shared.canonical(fingerprint).encode())[:24]
    writer = Writer(store, generation)
    counts = Counter()
    spill = Path(store.root) / "work/duckdb-v1-acquired"
    spill.mkdir(parents=True, exist_ok=True)
    if allowance is not None:
        store.allowance = allowance - spill_limit
    try:
        with closing(duckdb.connect()) as connection:
            connection.execute("SET memory_limit=" + shared.literal(config.get("duckdb_memory_limit", "4GB")))
            connection.execute("SET temp_directory=" + shared.literal(spill))
            connection.execute("SET max_temp_directory_size=" + shared.literal(str(spill_limit) + "B"))
            present = source_view(connection, inputs)
            if present:
                counts.update(dict(zip(("source_rows_with_overlap", "unique_native_vault_logs", "acquired_native_vault_logs", "reference_native_vault_logs", "overlapping_native_vault_logs", "conflicting_native_vault_logs"),
                    connection.execute("SELECT (SELECT count(*) FROM source_rows),count(*),count(*) FILTER(WHERE has_acquisition),count(*) FILTER(WHERE has_reference),count(*) FILTER(WHERE has_reference AND has_acquisition),count(*) FILTER(WHERE source_conflict) FROM events").fetchone())))
                counts["unsafe_or_unknown_signature_blocks"] = len(inputs.bad_blocks)
                header_schema = pa.schema([("block_number", pa.int64()), ("block_hash", pa.string()), ("timestamp", pa.int64()),
                                           ("source_ref", pa.string()), ("source_sha256", pa.string()), ("origin", pa.string())])
                connection.register("header_sources", pa.Table.from_pylist(inputs.header_rows, schema=header_schema))
                connection.execute("CREATE TEMP TABLE header_unique AS SELECT block_number,block_hash,first(timestamp) AS timestamp,count(DISTINCT timestamp)>1 header_conflict,to_json(list_sort(list(DISTINCT concat(source_ref,':',source_sha256)))) header_provenance_json FROM header_sources GROUP BY block_number,block_hash")
                counts["unique_retained_headers"] = connection.execute("SELECT count(*) FROM header_unique").fetchone()[0]
                counts["conflicting_retained_headers"] = connection.execute("SELECT count(*) FROM header_unique WHERE header_conflict").fetchone()[0]
                sql = "SELECT e.*,CASE WHEN NOT h.header_conflict THEN h.timestamp END AS timestamp,h.header_provenance_json,coalesce(h.header_conflict,false) header_conflict FROM events e LEFT JOIN header_unique h USING(block_number,block_hash) WHERE e.position_key IS NOT NULL AND e.event_name IN (" + ",".join(map(shared.literal, sorted(v1.POSITION_EVENTS))) + ") ORDER BY position_key,block_number,transaction_index,log_index,source_identity"
                for key, events in itertools.groupby(shared.stream_rows(connection, sql), key=lambda row: row["position_key"]):
                    rows = list(events)
                    counts["position_keys"] += 1
                    counts["position_event_records"] += len(rows)
                    counts["timed_position_event_records"] += sum(row["timestamp"] is not None for row in rows)
                    prepare_key(rows, inputs, writer)
            files = writer.finish()
            result = {"status": "tentative_committed_native_v1_reconstruction" if present else "no_committed_v1_native_events",
                      "generation": generation, "protocol_version": "v1", "network_requests": 0,
                      "full_population_complete": False, "source_counts": dict(counts), "counts": dict(writer.counts), "files": files,
                      "row_eligibility_counts": {table: dict(values) for table, values in writer.eligibility_counts.items()},
                      "source_fingerprint": fingerprint, "verified_native_query_block_intervals": inputs.ranges,
                      "retained_vault_source_semantics_verified": inputs.source_semantics_verified,
                      "vault_source_code_ref": getattr(inputs, "source_code_ref", None),
                      "limitations": ["Retained source-code semantics are separate from per-event historical bytecode verification and changing rules.",
                                      "Close/Liquidate emitted stored size is predelete; supported postdelete zeros are separate derived fields.",
                                      "Only exact number-and-hash-matched retained headers provide timestamps; unknown time remains null.",
                                      "First sampled apparent openings stay carry-in unresolved unless a reference anchor or covered prior terminal proves the opening.",
                                      "Native ordered contract increase inventory is not router request-time training eligibility.",
                                      "Position state and its own emitted fees are not full account equity; no transaction-only fee or cash-flow join is performed.",
                                      "ClosePosition may also follow the liquidation entry point; absence of LiquidatePosition is not proof of voluntary closure.",
                                      "Missing native ranges, source/order conflicts and inconsistent transitions split fragments; unresolved follow-up stays censored."]}
            store.save("manifests/acquired-v1-preparation.json", result)
            return result
    finally:
        if allowance is not None:
            store.allowance = allowance
