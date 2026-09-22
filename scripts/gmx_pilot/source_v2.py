"""Bounded, offline V2 execution evidence; never a source-order or cash replay.

PositionChanges are the only primary rows. Created/Executed records are metadata,
not extra instructions. The caller resolves same-block ordering and lifecycles.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import re
import shutil
import time

SCALE = 10**30
TOKEN_SOURCE = ("work/reference-handoff-2026-09-14/agentic-risk-team-handoff/"
                ".local/gmx-audit/v2/evidence/051-official-token-config.response")
TOKEN_SOURCE_SHA = "84ff652108b36543d0dc700fb16143b264f4e51b311e8ff00e9c101b617c4f9b"
# Explicit Arbitrum entries in the authenticated, dated official token config.
TOKEN_DECIMALS = {
    "0xaf88d065e77c8cc2239327c5edb3a432268e5831": 6,
    "0x82af49447d8a07e3bd95bd0d56f35241523fbab1": 18,
    "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f": 8,
    "0x5d3a1ff2b6bab83b63cd9ad0787074081a52ef34": 18,
    "0x5979d7b546e38e414f7e9822514be443a4800529": 18,
    "0x6c84a8f1c29108f47a79964b5fe888d4f4d0de40": 18,
}


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def _integer(value, signed=False):
    if type(value) is int:
        result = value
    elif isinstance(value, str) and re.fullmatch(r"-?(0|[1-9][0-9]*)" if signed else r"0|[1-9][0-9]*", value):
        result = int(value)
    else:
        raise ValueError("missing_or_noncanonical_integer")
    if not signed and result < 0:
        raise ValueError("negative_unsigned_integer")
    return result


def _values(row):
    value = row.get("source_values_json")
    return json.loads(value) if isinstance(value, str) else (value or {})


def _slot(row):
    return f"42161:v2:{row['market']}:{row['position_key']}"


def _same_execution(primary, action, executed):
    fields = ("account", "market", "position_key", "is_long", "order_key")
    if any(primary.get(k) != action.get(k) for k in fields):
        return False
    if executed and any(primary.get(k) != action.get(k) for k in
                        ("timestamp_seconds", "size_delta_usd_raw")):
        return False
    return True


def normalize(primary, actions, window_id):
    """Convert one prepared primary row without guessing within-block order."""
    p = primary
    values = _values(p)
    warnings, issues = [], []
    created = [a for a in actions if a.get("event_name") == "OrderCreated"]
    executed = [a for a in actions if a.get("event_name") == "OrderExecuted"]
    good_created = [a for a in created if _same_execution(p, a, False)]
    good_executed = [a for a in executed if _same_execution(p, a, True)]
    if not executed:
        warnings.append("missing_executed_metadata")
    elif len(executed) != 1 or len(good_executed) != 1:
        issues.append("conflicting_or_ambiguous_executed_metadata")
    if len(good_created) != 1:
        warnings.append("missing_or_ambiguous_created_metadata")
    ex = _values(good_executed[0]) if len(good_executed) == 1 else {}
    order_type = ex.get("orderType")
    try:
        order_type = _integer(order_type) if order_type is not None else None
    except ValueError:
        issues.append("invalid_order_type")
        order_type = None
    delta = post = pre = None
    event = p.get("event_name")
    try:
        delta = _integer(p.get("size_delta_usd_raw"))
        post = _integer(p.get("source_size_usd_raw"))
        if event not in ("increase", "decrease"):
            raise ValueError("unknown_position_change_type")
        pre = post - delta if event == "increase" else post + delta
        if pre < 0:
            raise ValueError("negative_pre_size")
    except ValueError as error:
        issues.append(str(error))
    if p.get("asset") not in ("BTC", "ETH") or type(p.get("is_long")) is not bool:
        issues.append("invalid_asset_or_direction")
    for key in ("account", "market", "position_key", "order_key", "source_identity", "payload_sha256"):
        if not p.get(key):
            issues.append("missing_" + key)
    try:
        block = _integer(p.get("block_number"))
        source_time = _integer(p.get("timestamp_seconds")) * 1000
    except ValueError:
        block = source_time = None
        issues.append("missing_execution_block_or_time")
    if p.get("value_versions", 1) != 1:
        issues.append("conflicting_primary_payload_versions")
    full_close = event == "decrease" and post == 0 and pre is not None and pre > 0
    kind = "context" if delta == 0 else event
    if order_type == 7:
        kind = "source_liquidation"
        if not full_close:
            issues.append("liquidation_not_verified_full_close")
    collateral_pre = collateral_post = collateral_delta = None
    try:
        collateral_post = _integer(p.get("collateral_amount_raw"))
        collateral_delta = _integer(p.get("collateral_delta_raw"), signed=event == "increase")
        collateral_pre = collateral_post - collateral_delta if event == "increase" else collateral_post + collateral_delta
        if collateral_pre < 0:
            raise ValueError("negative_pre_collateral")
    except ValueError:
        collateral_pre = None
        warnings.append("unresolved_collateral_state")
    token = p.get("collateral_token")
    collateral_usd = ratio = gross_usd = price_usd = None
    price = None
    try:
        price = _integer(values.get("collateralTokenPriceMin"))
        if price == 0 or token not in TOKEN_DECIMALS:
            raise ValueError("unverified_price_or_token_scale")
        if collateral_post is None or collateral_post < 0:
            raise ValueError("invalid_collateral_balance")
        with localcontext() as ctx:
            ctx.prec = max(90, len(str(collateral_post * price)) + 2)
            collateral_usd = str(Decimal(collateral_post * price) / SCALE)
            price_usd = str(Decimal(price) / (10 ** (30 - TOKEN_DECIMALS[token])))
            if collateral_post > 0 and post is not None:
                ratio = str(Decimal(post) / (collateral_post * price))
        if collateral_post == 0:
            warnings.append("zero_collateral_ratio_undefined")
    except ValueError:
        warnings.append("collateral_valuation_unavailable")
    gross_raw = None
    gross_basis = "unknown_or_not_an_increase"
    if event == "increase" and len(created) == 1 and len(good_created) == 1 and price is not None and collateral_usd is not None:
        creation = good_created[0]
        cv = _values(creation)
        try:
            swap = cv.get("swapPath")
            if isinstance(swap, str):
                swap = json.loads(swap)
            if (swap != [] or str(cv.get("initialCollateralTokenAddress", "")).lower() != token
                    or _integer(creation.get("timestamp_seconds")) > _integer(p.get("timestamp_seconds"))):
                raise ValueError("created_input_not_comparable")
            amount = _integer(cv.get("initialCollateralDeltaAmount"))
            gross_raw = str(amount)
            with localcontext() as ctx:
                ctx.prec = max(90, len(str(amount * price)) + 2)
                gross_usd = str(Decimal(amount * price) / SCALE)
            gross_basis = "created_order_input_same_token_empty_swap_path_valued_at_execution_min_price"
        except (ValueError, TypeError, json.JSONDecodeError):
            warnings.append("gross_input_unresolved")
    native = (p.get("native_order_available") is True and p.get("native_log_identity")
              and p.get("block_hash") and p.get("transaction_hash"))
    tx_index = log_index = None
    if native:
        try:
            tx_index, log_index = _integer(p.get("transaction_index")), _integer(p.get("log_index"))
        except ValueError:
            warnings.append("incomplete_native_order_proof")
    typed = {
        "collateral_unit": "collateral_token_smallest_units", "collateral_token_decimals": TOKEN_DECIMALS.get(token),
        "collateral_token_metadata_ref": TOKEN_SOURCE, "collateral_token_metadata_sha256": TOKEN_SOURCE_SHA,
        "collateral_token_metadata_status": "dated_official_config_not_per_block_token_audit",
        "collateral_price_raw": values.get("collateralTokenPriceMin"), "collateral_price_usd": price_usd,
        "collateral_valuation_time_ms": source_time, "collateral_valuation_basis": "execution_collateral_min_price",
        "collateral_delta_semantics": "signed_net_after_charges" if event == "increase" else "initial_minus_final_balance_not_wallet_proceeds",
        "gross_input_raw": gross_raw, "gross_input_basis": gross_basis,
        "base_pnl_usd_raw": values.get("basePnlUsd"), "base_pnl_unit": "USD_1e30_action_component",
        "primary_fees_amount_raw": values.get("feesAmount"),
        "executed_fees": {k: ex.get(k) for k in ("positionFeeAmount", "traderDiscountAmount", "fundingFeeAmount", "borrowingFeeAmount", "liquidationFeeAmount", "collateralTotalCostAmount")},
        "executed_fee_amount_unit": "collateral_token_smallest_units",
        "fees_are_source_context_only": True, "aggregate_and_components_must_not_be_added": True,
        "execution_amount_out_raw": ex.get("executionAmountOut"), "wallet_delivery_verified": False,
        "selected_leverage_setting": None,
    }
    evidence = {"primary": p, "created": created, "executed": executed, "typed": typed,
                "warnings": warnings, "native_order_proven": bool(native and tx_index is not None and log_index is not None)}
    record = {
        "window_id": window_id, "source_id": p.get("source_identity"), "payload_sha256": p.get("payload_sha256"),
        "account": p.get("account"), "protocol": "v2", "asset": p.get("asset"),
        "side": 1 if p.get("is_long") is True else -1, "slot": _slot(p),
        "source_time_ms": source_time, "block": block, "tx_index": tx_index, "log_index": log_index,
        "pre_size_raw": str(pre) if pre is not None else None, "post_size_raw": str(post) if post is not None else None,
        "delta_size_raw": str(delta) if delta is not None else None, "kind": kind, "full_close": full_close,
        "valid": not issues, "issue": ";".join(issues) or None, "warnings": warnings,
        "source_pre_collateral_raw": str(collateral_pre) if collateral_pre is not None else None,
        "source_post_collateral_raw": str(collateral_post) if collateral_post is not None else None,
        "collateral_unit": "collateral_token_smallest_units", "collateral_token": token,
        "collateral_usd": collateral_usd, "source_ratio": ratio, "gross_input_usd": gross_usd,
        "source_ratio_denominator": "post_collateral_at_execution_min_price",
        "source_order_type": order_type, "position_lifecycle_id": ex.get("positionLifecycleId"),
        "twap_group_id": ex.get("twapGroupId"), "number_of_parts": ex.get("numberOfParts"),
        "raw_evidence_json": _json(evidence),
    }
    return record


def _month_start(entry):
    return int(datetime(int(entry["year"]), int(entry["month"]), 1, tzinfo=timezone.utc).timestamp() * 1000)


def extract(root: Path, manifest: dict, windows: list[dict], out: Path, *, limits=None) -> dict:
    """Authenticate manifest-listed inputs and return bounded records/anchors.

    Prior latest-block ties are retained as unavailable anchors, never ID-sorted
    into chronology. Serialized result order is only for reproducibility.
    """
    import duckdb
    from .selection import adapter_limits
    caps = adapter_limits(limits)
    started = time.monotonic()
    root, out = Path(root).resolve(), Path(out).resolve()
    if out == root or root in out.parents:
        raise ValueError("pilot_outputs_must_be_outside_source_dataset")
    dest = out / "v2"
    dest.mkdir(parents=True, exist_ok=True)
    ids, accounts, per_account = set(), set(), Counter()
    for w in windows:
        if w["id"] in ids or not re.fullmatch(r"0x[0-9a-f]{40}", w["account"]):
            raise ValueError("invalid_or_duplicate_window")
        lo, hi = _integer(w["start_ms"]), _integer(w["end_ms"])
        if not 0 < hi - lo <= caps['days_per_window'] * 86400000:
            raise ValueError("window_duration_exceeds_limit")
        ids.add(w["id"]); accounts.add(w["account"]); per_account[w["account"]] += 1
    if len(accounts) > caps['accounts'] or any(n > caps['windows_per_account'] for n in per_account.values()):
        raise ValueError("account_window_limit")
    if not windows:
        return {"records": [], "anchors": [], "diagnostics": {}, "inputs": []}
    inputs = []
    max_end = max(w["end_ms"] for w in windows)
    tables = {}
    for table in ("position_changes", "trade_actions"):
        tables[table] = []
        for entry in manifest["files"]:
            if entry.get("protocol") != "v2" or entry.get("table") != table or _month_start(entry) >= max_end:
                continue
            path = (root / entry["path"]).resolve()
            if root not in path.parents or _hash(path) != entry["sha256"]:
                raise ValueError("manifest_input_integrity_failure: " + entry["path"])
            tables[table].append(str(path)); inputs.append(dict(entry))
    token_path = root / TOKEN_SOURCE
    if _hash(token_path) != TOKEN_SOURCE_SHA:
        raise ValueError("token_metadata_integrity_failure")
    inputs.append({"path": TOKEN_SOURCE, "sha256": TOKEN_SOURCE_SHA, "kind": "dated_token_metadata"})
    disk = shutil.disk_usage(dest)
    spill_cap = min(4 * 1024**3, disk.free - max(399043633152, int(disk.total * .2)) - 1024**3)
    if spill_cap <= 0:
        raise ValueError("insufficient_reserved_disk_space")
    con = duckdb.connect()
    records, anchors = [], []
    try:
        memory_gib = 6 if limits is None else caps['memory_gib']
        con.execute("SET memory_limit=?", [str(memory_gib)+'GB']); con.execute("SET threads=4")
        con.execute("SET preserve_insertion_order=false")
        con.execute("SET temp_directory=?", [str(dest / "spill")])
        con.execute("SET max_temp_directory_size=?", [str(spill_cap) + "B"])
        if not tables["position_changes"]:
            raise ValueError("missing_v2_primary_files")
        con.read_parquet(tables["position_changes"]).create_view("primary_all")
        con.execute("CREATE TEMP TABLE windows(window_id VARCHAR, account VARCHAR, start_ms BIGINT, end_ms BIGINT)")
        con.executemany("INSERT INTO windows VALUES (?,?,?,?)", [(w["id"], w["account"], w["start_ms"], w["end_ms"]) for w in windows])
        # Predicate pushdown and a narrow account filter avoid materialising the population.
        con.execute("CREATE TEMP TABLE selected AS SELECT w.window_id,p.* FROM primary_all p JOIN windows w ON p.account=w.account AND p.timestamp_seconds*1000>=w.start_ms AND p.timestamp_seconds*1000<w.end_ms WHERE p.asset IN ('BTC','ETH')")
        counts = dict(con.execute("SELECT window_id,count(*) FROM selected GROUP BY window_id").fetchall())
        if any(n > caps['primary_actions_per_window'] for n in counts.values()) or sum(counts.values()) > caps['primary_actions_total']:
            raise ValueError("primary_action_limit_exceeded_before_scenario_replication")
        def rows(query):
            cur = con.execute(query)
            names = [x[0] for x in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]
        primary = rows("SELECT * FROM selected")
        actions = defaultdict(list)
        if primary and tables["trade_actions"]:
            con.read_parquet(tables["trade_actions"]).create_view("actions")
            metadata_cap = max(100000, caps['primary_actions_total']*5)
            selected_actions = rows("SELECT * FROM actions WHERE order_key IN (SELECT DISTINCT order_key FROM selected) AND event_name IN ('OrderCreated','OrderExecuted') LIMIT "+str(metadata_cap+1))
            if len(selected_actions) > metadata_cap:
                raise ValueError("joined_metadata_limit_exceeded")
            for row in selected_actions:
                actions[row["order_key"]].append(row)
        for row in primary:
            window_id = row.pop("window_id")
            records.append(normalize(row, sorted(actions[row["order_key"]], key=lambda a: (a["source_identity"], a["payload_sha256"])), window_id))
        # Only the latest prior block per reusable slot. Multiple rows there remain
        # unresolved, including equal timestamps; no tie is silently picked.
        prior_cap = max(10000, caps['accounts']*1000)
        prior = rows("""SELECT * FROM (
            SELECT w.window_id,p.*,dense_rank() OVER(PARTITION BY w.window_id,p.market,p.position_key ORDER BY p.block_number DESC NULLS LAST) AS prior_rank
            FROM primary_all p JOIN windows w ON p.account=w.account AND p.timestamp_seconds*1000<w.start_ms
            WHERE p.asset IN ('BTC','ETH')) WHERE prior_rank=1 LIMIT """+str(prior_cap+1))
        if len(prior) > prior_cap:
            raise ValueError("prior_anchor_candidate_limit_exceeded")
        groups = defaultdict(list)
        for row in prior:
            groups[(row["window_id"], _slot(row))].append(row)
        for (window_id, slot), candidates in sorted(groups.items()):
            valid = len(candidates) == 1 and candidates[0].get("block_number") is not None
            if valid:
                valid = normalize(candidates[0], [], window_id)["valid"]
            p = candidates[0] if valid else None
            anchors.append({"window_id": window_id, "slot": slot, "protocol": "v2",
                "account": candidates[0]["account"], "asset": candidates[0]["asset"],
                "size_raw": p.get("source_size_usd_raw") if p else None,
                "collateral_raw": p.get("collateral_amount_raw") if p else None,
                "source_id": p["source_identity"] if p else None,
                "time_ms": p["timestamp_seconds"] * 1000 if p else None,
                "block": p["block_number"] if p else None, "valid": valid,
                "status": "latest_prior_indexed_post_state" if valid else ("ambiguous_latest_prior_block" if len(candidates) != 1 else "invalid_prior_state"),
                "raw_evidence_json": _json(sorted(candidates, key=lambda r: r["source_identity"]))})
        existing = {(a["window_id"], a["slot"]) for a in anchors}
        for row in records:
            key = (row["window_id"], row["slot"])
            if key not in existing:
                anchors.append({"window_id": key[0], "slot": key[1], "account": row["account"], "protocol": "v2", "asset": row["asset"],
                    "size_raw": None, "collateral_raw": None, "source_id": None, "time_ms": None,
                    "valid": False, "status": "no_previous_observation", "raw_evidence_json": "[]"})
                existing.add(key)
    finally:
        con.close()
    records.sort(key=lambda r: (r["window_id"], r["source_time_ms"] or 0, r["block"] or 0, r["source_id"]))
    anchors.sort(key=lambda a: (a["window_id"], a["slot"]))
    per_window = Counter(r["window_id"] for r in records)
    diagnostics = {"primary_records": len(records), "per_window": {w["id"]: per_window[w["id"]] for w in windows},
        "kinds": dict(Counter(r["kind"] for r in records)), "invalid_records": sum(not r["valid"] for r in records),
        "warnings": dict(Counter(w for r in records for w in r["warnings"])),
        "anchor_statuses": dict(Counter(a["status"] for a in anchors)),
        "serialization_order_is_not_source_chronology": True, "native_order_invented": False,
        "network_calls": 0, "dataset_writes": 0, "elapsed_seconds": round(time.monotonic() - started, 3),
        "resources": {"memory_limit": str(memory_gib)+"GB", "threads": 4, "spill_cap_bytes": spill_cap}}
    for name, value in (("records", records), ("anchors", anchors), ("diagnostics", diagnostics), ("inputs", inputs)):
        path = dest / (name + (".jsonl" if isinstance(value, list) and name in ("records", "anchors") else ".json"))
        text = "".join(_json(row) + "\n" for row in value) if path.suffix == ".jsonl" else json.dumps(value, indent=2, sort_keys=True) + "\n"
        path.write_text(text)
    return {"records": records, "anchors": anchors, "diagnostics": diagnostics, "inputs": inputs}
