#!/usr/bin/env python3
"""Rebuild the verified handoff's small research slice, entirely offline.

The frozen handoff stays read-only. This module imports the existing evidence
builder (which has no acquisition or import-time writes) and reuses its exact
integer checks. It does not certify a representative cohort or bulk completion.
Only PyArrow is needed to write the small Parquet tables; DuckDB queries them
without another database copy. Run this with the collector's Python environment.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import statistics
from decimal import Decimal, localcontext


ORIGIN = "verified-handoff-2026-09-14"
POSITION_PREFIX = "squid:42161:v2:positionChanges:"
ORDER_PREFIX = "squid:42161:v2:tradeActions:"
EXPOSURE_SCOPE = "Arbitrum GMX V2 indexed position portfolio through each selected case cutoff"
CASE_FILES = {
    "eth": ".local/gmx-recovery/earlier-accounts/closed_2023-positions.json",
    "avax": ".local/gmx-recovery/earlier-accounts/liquidated_2024-positions.json",
    "pepe": ".local/gmx-recovery/accounts/pepe-positions.json",
    "btc": ".local/gmx-recovery/accounts/btc-positions.json",
}
def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w") as stream:
        stream.write(json.dumps(value, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def write_parquet(path, rows):
    """Atomic replacement makes an interrupted/repeated offline rebuild harmless."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Explicitly include the union of keys; Arrow otherwise infers from row one.
    columns = sorted({key for row in rows for key in row})
    values = {key: [row.get(key) for row in rows] for key in columns}
    arrays = {}
    for key, items in values.items():
        # Empty/null evidence stays nullable, rather than becoming a zero value.
        if not any(value is not None for value in items):
            arrays[key] = pa.array(items, type=pa.string())
        else:
            arrays[key] = pa.array(items)
    table = pa.table(arrays)
    table = table.replace_schema_metadata({
        b"origin": ORIGIN.encode(),
        b"monetary_storage": b"lossless native integer and decimal strings; floats only for statistics",
        b"scope": EXPOSURE_SCOPE.encode(),
    })
    temporary = path.with_suffix(path.suffix + ".tmp")
    pq.write_table(table, temporary, compression="zstd", use_dictionary=True,
                   write_statistics=True, row_group_size=65536)
    with temporary.open("rb") as stream:
        os.fsync(stream.fileno())
    # Validate the full values, including uint256 strings and nulls, before commit.
    if pq.read_table(temporary).to_pylist() != table.to_pylist():
        raise ValueError("Parquet round trip changed values: " + str(path))
    digest = file_hash(temporary)
    if path.exists() and file_hash(path) == digest:
        temporary.unlink()
    else:
        os.replace(temporary, path)
    return {"rows": len(rows), "bytes": path.stat().st_size, "sha256": digest,
            "columns": columns, "compression": "zstd"}


class Evidence:
    def __init__(self, reference_root, data_root):
        self.root = Path(reference_root).resolve()
        self.data_root = Path(data_root).resolve()
        # The dataset budget must include the retained evidence on this volume.
        self.root.relative_to(self.data_root)
        self.files = {}

    def provenance(self, relative, row=None):
        path = self.root / relative
        if relative not in self.files:
            self.files[relative] = {"path": str(path.relative_to(self.data_root)),
                                    "bytes": path.stat().st_size,
                                    "sha256": file_hash(path)}
        result = {"origin": ORIGIN, "provenance_path": self.files[relative]["path"],
                  "provenance_sha256": self.files[relative]["sha256"]}
        if row is not None:
            result["provenance_row_index"] = row
        return result

    def rows(self, relative):
        rows = read_json(self.root / relative)
        if not isinstance(rows, list):
            raise ValueError("Expected list of records: " + relative)
        return [dict(row, **self.provenance(relative, i)) for i, row in enumerate(rows)]


def evidence_builder(reference_root):
    # Reviewed module has only standard-library imports, function definitions and
    # path constants at module scope. Its main guard is never invoked here.
    module_path = Path(__file__).with_name("gmx_experiment_evidence.py")
    spec = importlib.util.spec_from_file_location("gmx_offline_evidence", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = Path(reference_root)
    module.AUDIT = module.ROOT / ".local/gmx-audit/v2"
    module.OUT = module.ROOT / ".local/gmx-recovery/experiment"
    return module


def exact_position_order(rows):
    """Resolve every same-position/block tie before any size replay.

    A transaction index is enough for the checked close/reopen in different
    transactions. Same-transaction ties would need log/sub-event order, which
    the selected indexer entities do not supply. IDs never break those ties.
    """
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["positionKey"], row["block"])].append(row)
    for group in grouped.values():
        if len(group) > 1:
            indices = [row.get("native_transaction_index") for row in group]
            if None in indices or len(set(indices)) != len(indices):
                raise ValueError("Unresolved same-position/block ordering")
    return sorted(rows, key=lambda row: (
        row["block"], row.get("native_transaction_index")
        if row.get("native_transaction_index") is not None else -1,
        row["positionKey"], row["id"]))


def reconstruct_intervals(history):
    """Emit post-block account exposure and separate per-position holding spans.

    All positions within a block are applied before the next holding interval.
    This avoids inventing ordering among unrelated same-block transactions with
    missing receipts. These intervals make no within-block state claim.
    """
    accounts = defaultdict(list)
    for row in history:
        accounts[row["account"].lower()].append(row)
    intervals, holdings = [], []
    for account, rows in sorted(accounts.items()):
        rows = exact_position_order(rows)
        blocks = defaultdict(list)
        for row in rows:
            blocks[row["block"]].append(row)
        block_ids = sorted(blocks)
        states, lifecycle, prior_rows = {}, {}, {}
        for i, block in enumerate(block_ids):
            events = blocks[block]
            timestamps = {row["timestamp"] for row in events}
            if len(timestamps) != 1:
                raise ValueError("Conflicting timestamps for one observed block")
            timestamp = next(iter(timestamps))
            for row in events:
                key = row["positionKey"]
                prior = states.get(key)
                before = int(prior["sizeInUsd"]) if prior else 0
                after = int(row["sizeInUsd"])
                if row["type"] not in ("increase", "decrease"):
                    raise ValueError("Unknown position change type")
                sign = 1 if row["type"] == "increase" else -1
                if before + sign * int(row["sizeDeltaUsd"]) != after or after < 0:
                    raise ValueError("Unanchored or non-reconciling size transition")
                if before == 0 and after > 0:
                    lifecycle[key] = "42161:v2:" + key + ":" + row["orderKey"]
                if before > 0:
                    previous = prior_rows[key]
                    holdings.append({
                        "holding_interval_id": POSITION_PREFIX + previous["id"],
                        "lifecycle_id": lifecycle[key], "account": account,
                        "position_key": key, "market": previous["market"],
                        "collateral_token": previous["collateralToken"],
                        "is_long": previous["isLong"],
                        "start_timestamp": previous["timestamp"],
                        "end_timestamp": timestamp,
                        "start_block": previous["block"], "end_block": block,
                        "size_usd_raw": previous["sizeInUsd"],
                        "size_tokens_raw": previous["sizeInTokens"],
                        "collateral_amount_raw": previous["collateralAmount"],
                        "state_source_id": POSITION_PREFIX + previous["id"],
                        "next_action_source_id": POSITION_PREFIX + row["id"],
                        "censored_at_account_cutoff": False,
                        "price_path_supported": False, "cost_path_supported": False,
                        "interval_boundary_semantics": "after start event, before end event; use native order for equal timestamps",
                    })
                states[key] = row
                prior_rows[key] = row
            open_states = [row for row in states.values() if int(row["sizeInUsd"]) > 0]
            next_block = block_ids[i + 1] if i + 1 < len(block_ids) else None
            intervals.append({
                "interval_id": f"42161:v2:{account}:after-block:{block}",
                "protocol": "v2", "chain_id": 42161, "account": account,
                "case": rows[0]["recovery_account_case"],
                "start_block": block, "end_block": next_block,
                "start_timestamp": timestamp,
                "end_timestamp": blocks[next_block][0]["timestamp"] if next_block else None,
                "gross_stored_size_usd_raw": str(sum(int(row["sizeInUsd"]) for row in open_states)),
                "open_position_count": len(open_states),
                "position_state_source_ids": sorted(POSITION_PREFIX + row["id"] for row in open_states),
                "block_event_source_ids": sorted(POSITION_PREFIX + row["id"] for row in events),
                "collateral_amounts_by_token_json": canonical(sum_collateral(open_states)),
                "complete_indexed_extraction": True,
                "reconstructed_position_sizes": True,
                "reconstructed_defined_account_exposure": True,
                "account_boundary": EXPOSURE_SCOPE,
                "cross_version_exposure_verified": False,
                "collateral_transition_verified": False,
                "reconciled_account_capital": False,
                "historical_rules_and_costs_supported": False,
                "continuous_price_path_supported": False,
                "censored_at_account_cutoff": next_block is None,
                "within_block_state_supported": False,
                "state_time_semantics": "after complete observed block; no extrapolation past case cutoff",
            })
        cutoff = rows[-1]["timestamp"]
        for key, row in sorted(states.items()):
            if int(row["sizeInUsd"]) > 0:
                holdings.append({
                    "holding_interval_id": POSITION_PREFIX + row["id"],
                    "lifecycle_id": lifecycle[key], "account": account,
                    "position_key": key, "market": row["market"],
                    "collateral_token": row["collateralToken"], "is_long": row["isLong"],
                    "start_timestamp": row["timestamp"], "end_timestamp": cutoff,
                    "start_block": row["block"], "end_block": rows[-1]["block"],
                    "size_usd_raw": row["sizeInUsd"], "size_tokens_raw": row["sizeInTokens"],
                    "collateral_amount_raw": row["collateralAmount"],
                    "state_source_id": POSITION_PREFIX + row["id"], "next_action_source_id": None,
                    "censored_at_account_cutoff": True,
                    "price_path_supported": False, "cost_path_supported": False,
                    "interval_boundary_semantics": "observed unchanged until case cutoff; outcome thereafter unknown",
                })
    return intervals, holdings


def sum_collateral(rows):
    totals = defaultdict(int)
    for row in rows:
        totals[row["collateralToken"].lower()] += int(row["collateralAmount"])
    return {token: str(amount) for token, amount in sorted(totals.items())}


def account_before_request(history, account, cutoff):
    rows = [row for row in history if row["account"].lower() == account.lower()]
    boundary_ambiguous = any(row["timestamp"] == cutoff for row in rows)
    states = {}
    for row in exact_position_order([row for row in rows if row["timestamp"] < cutoff]):
        states[row["positionKey"]] = row
    return [row for _, row in sorted(states.items()) if int(row["sizeInUsd"]) > 0], boundary_ambiguous


def join_completed_candles(candles, cutoff, period_seconds, lookback=6):
    """Three demo statistics on six closes, all from strictly completed bars.

    Six bars are a demonstration lookback, not a forecast horizon or monitor
    cadence. A one-period maximum age is explicit. Missing/gapped/stale inputs
    produce null statistics; no rows are interpolated or upsampled.
    """
    eligible = sorted((row for row in candles
                       if row["period_seconds"] == period_seconds
                       and row["bar_end_timestamp"] < cutoff),
                      key=lambda row: row["bar_end_timestamp"])
    chosen = eligible[-lookback:]
    timestamps = [row["bar_end_timestamp"] for row in chosen]
    age = cutoff - timestamps[-1] if timestamps else None
    regular = len(set(timestamps)) == len(timestamps) and all(
        b - a == period_seconds for a, b in zip(timestamps, timestamps[1:]))
    supported = len(chosen) == lookback and regular and age <= period_seconds
    result = {
        "period_seconds": period_seconds, "lookback_close_observations": lookback,
        "minimum_close_observations": lookback, "maximum_price_age_seconds": period_seconds,
        "input_observations": len(chosen), "latest_candle_end_timestamp": timestamps[-1] if timestamps else None,
        "latest_candle_age_seconds": age, "input_cadence_regular": regular,
        "eligible_for_demo_statistics": supported,
        "stat_recent_return": None, "stat_moving_average_distance": None,
        "stat_realised_log_return_volatility": None,
        "input_candle_source_ids": [row["source_id"] for row in chosen],
        "historical_publication_time_known": False,
        "timing_convention": "retrospective completed candle end strictly before request; publication delay unknown",
        "missing_reason": None if supported else "insufficient, irregular, or older than one native candle period",
    }
    if supported:
        prices = [Decimal(row["close"]) for row in chosen]
        if any(price <= 0 for price in prices):
            raise ValueError("Nonpositive close cannot enter log-return features")
        with localcontext() as context:
            context.prec = 80
            result["stat_recent_return"] = float(prices[-1] / prices[0] - 1)
            result["stat_moving_average_distance"] = float(prices[-1] / (sum(prices) / len(prices)) - 1)
            returns = [math.log(float(b / a)) for a, b in zip(prices, prices[1:])]
        result["stat_realised_log_return_volatility"] = statistics.stdev(returns)
    return result


def latest_oracle(observations, token, cutoff, freshness_seconds):
    # Same-second observations are deliberately excluded when request log order
    # is not known. Block timestamps are not off-chain publication timestamps.
    rows = [row for row in observations if row["token"].lower() == token.lower()
            and row["block_timestamp"] < cutoff]
    row = max(rows, key=lambda value: (value["block_timestamp"], value["onchain_observation_block"],
              value["transaction_index"], value["log_index"])) if rows else None
    age = cutoff - row["block_timestamp"] if row else None
    return row, age, bool(row and age <= freshness_seconds)


def coverage_rows(charts, oracles):
    groups = defaultdict(list)
    for row in charts:
        groups[(row["episode"], row["symbol"], row["period_seconds"])].append(row)
    output = []
    for (episode, symbol, period), rows in sorted(groups.items()):
        times = sorted(row["bar_start_timestamp"] for row in rows)
        deltas = [b - a for a, b in zip(times, times[1:])]
        output.append({"kind": "chart_context", "episode": episode, "symbol": symbol,
                       "period_seconds": period, "rows": len(rows),
                       "first_timestamp": times[0], "last_timestamp": times[-1],
                       "max_observed_gap_seconds": max(deltas) if deltas else None,
                       "native_cadence_complete_in_selected_span": all(delta == period for delta in deltas),
                       "conventional_screen_flagged_rows": sum(not row["passes_conventional_ohlc_screen"] for row in rows),
                       "selected_windows_only": True, "exact_contract_risk_path_supported": False})
    groups = defaultdict(list)
    for row in oracles:
        # Group by token AND UTC month; never report a multi-year gap as a
        # within-window oracle gap or claim scanned continuity from this table.
        from datetime import datetime, timezone
        month = datetime.fromtimestamp(row["block_timestamp"], timezone.utc).strftime("%Y-%m")
        groups[(row["token"], row["symbol"], month)].append(row)
    for (token, symbol, month), rows in sorted(groups.items()):
        times = sorted(set(row["block_timestamp"] for row in rows))
        output.append({"kind": "oracle_emission", "symbol": symbol, "token": token,
                       "month": month, "rows": len(rows), "period_seconds": None,
                       "first_timestamp": times[0], "last_timestamp": times[-1],
                       "max_observed_gap_seconds": max((b-a for a, b in zip(times, times[1:])), default=None),
                       "native_cadence_complete_in_selected_span": None,
                       "selected_windows_only": True, "exact_contract_risk_path_supported": False})
    return output


def prepare(data_root, reference_root):
    """Return a committed manifest after deterministic, network-free preparation."""
    data_root, reference_root = Path(data_root).resolve(), Path(reference_root).resolve()
    evidence = Evidence(reference_root, data_root)
    manifest_path = data_root / "manifests/reference-preparation.json"
    atomic_json(manifest_path, {"status": "rebuilding", "origin": ORIGIN,
                               "full_population_complete": False,
                               "reference_root": str(reference_root)})
    builder = evidence_builder(reference_root)
    # Reproduction also exercises the selected request/outcome timing assertions.
    history, history_notes = builder.position_history()
    audit = builder.build()
    lifecycles, descriptive = builder.describe_history(history)
    inputs = {}
    positions = []
    for case, relative in CASE_FILES.items():
        collection = read_json(reference_root / relative)
        for i, row in enumerate(collection["rows"]):
            if row["id"] in inputs:
                raise ValueError("Duplicate reference positionChanges ID")
            inputs[row["id"]] = dict(row, **evidence.provenance(relative, i))
    for row in history:
        source = inputs[row["id"]]
        positions.append(dict(row, source_id=POSITION_PREFIX + row["id"],
                              chain_id=42161, protocol="v2", source_entity="positionChanges",
                              original_entity_json=canonical({k: v for k, v in source.items()
                                                              if not k.startswith("provenance_") and k != "origin"}),
                              **{k: source[k] for k in ("origin", "provenance_path", "provenance_sha256", "provenance_row_index")}))
    intervals, holdings = reconstruct_intervals(history)
    cutoff_by_case = {case: max(row["timestamp"] for row in history if row["recovery_account_case"] == case)
                      for case in CASE_FILES}
    history_by_lifecycle = defaultdict(list)
    for event in history:
        history_by_lifecycle[event["inferred_lifecycle_id"]].append(event)
    for row in lifecycles:
        row["lifecycle_id"] = "42161:v2:" + row["inferred_lifecycle_id"]
        row["protocol"] = "v2"
        row["chain_id"] = 42161
        row["account"] = row["account"].lower()
        row["complete_indexed_extraction"] = True
        row["position_size_reconciled"] = True
        row["independent_full_settlement_verified"] = False
        row["adequate_terminal_outcome_followup"] = row["observed_closed"]
        row["censored_at_timestamp"] = None if row["observed_closed"] else cutoff_by_case[row["recovery_account_case"]]
        row["full_experiment_ready"] = False
        row["origin"] = ORIGIN
        lifecycle_events = history_by_lifecycle[row["inferred_lifecycle_id"]]
        row["opening_source_id"] = POSITION_PREFIX + lifecycle_events[0]["id"]
        terminal = next((event for event in lifecycle_events if int(event["sizeInUsd"]) == 0), None)
        row["terminal_source_id"] = POSITION_PREFIX + terminal["id"] if terminal else None
    for row in intervals + holdings:
        row["origin"] = ORIGIN

    chart_relative = ".local/gmx-recovery/market-paths/chart-observations.json"
    charts = evidence.rows(chart_relative)
    response_cache = {}
    for row in charts:
        relative = ".local/gmx-recovery/market-paths/" + row["source_file"]
        if relative not in response_cache:
            response_cache[relative] = read_json(reference_root / relative)
        original = response_cache[relative][row["source_row_index"]]
        request_relative = relative.removesuffix(".response") + ".request.json"
        request = read_json(reference_root / request_relative)
        if "/prices/ohlcv?" not in request["url"]:
            raise ValueError("Unreviewed chart source/timestamp semantics")
        assert original["timestamp"] == row["bar_start_timestamp"] * 1000
        assert all(str(original[field]) == row[field] for field in ("open", "high", "low", "close"))
        provenance = evidence.provenance(relative)
        evidence.provenance(request_relative)
        row.update({"source_id": f"gmx-chart:42161:{row['symbol']}:{row['period_seconds']}:{row['bar_start_timestamp']}",
                    "source_response_path": provenance["provenance_path"],
                    "source_response_sha256": provenance["provenance_sha256"],
                    "source_url": request["url"], "source_timestamp_raw": str(original["timestamp"]),
                    "source_timestamp_unit": "milliseconds", "volume": None,
                    "protocol": "shared_chart", "chain_id": 42161})
    assert len(charts) == 6071 and len({r["source_id"] for r in charts}) == 6071
    flagged = [row for row in charts if not row["passes_conventional_ohlc_screen"]]
    assert len(flagged) == 6 and all(row["open_equals_prior_close_where_checked"] for row in flagged)
    oracles = evidence.rows(".local/gmx-recovery/market-paths/oracle-observations.json")
    for row in oracles:
        row["source_id"] = f"chain:42161:{row['transaction_hash']}:{row['log_index']}:{row['token'].lower()}"
        row["event_fields_raw_json"] = canonical(row.pop("event_fields_raw"))
        row["protocol"] = "v2"
        row["chain_id"] = 42161
    assert len(oracles) == len({row["source_id"] for row in oracles}) == 2888

    order_relative = ".local/gmx-audit/v2/cohort.json"
    orders, order_by_id = [], {}
    for episode, rows in read_json(reference_root / order_relative)["data"].items():
        for i, raw in enumerate(rows):
            row = dict(raw, episode=episode, source_id=ORDER_PREFIX + raw["id"],
                       protocol="v2", chain_id=42161, **evidence.provenance(order_relative, i))
            # Arrays stay semantically exact in JSON instead of varying Arrow
            # list schemas; the source retains every original indexed field.
            for key, value in list(row.items()):
                if isinstance(value, (list, dict)):
                    row[key] = canonical(value)
            orders.append(row)
            order_by_id[raw["id"]] = raw
    assert len(orders) == len(order_by_id) == 39
    markets_relative = ".local/gmx-audit/v2/markets.json"
    markets = [dict(row, protocol="v2", chain_id=42161,
                    active_from_timestamp=None, active_to_timestamp=None,
                    historical_active_interval_verified=False,
                    **evidence.provenance(markets_relative, i))
               for i, row in enumerate(read_json(reference_root / markets_relative)["data"]["markets"])]
    market_index = {row["id"].lower(): row["indexToken"] for row in markets}
    symbol_by_token = {row["token"].lower(): row["symbol"] for row in oracles}

    candidates, outcomes, features = [], [], []
    for candidate in audit["gate-candidates.json"]:
        request = order_by_id[candidate["provenance"]["request_event_id"]]
        cutoff = candidate["inputs"]["information_cutoff_timestamp"]
        previous, ambiguous = account_before_request(history, candidate["account"], cutoff)
        selected = next((row for row in previous if row["positionKey"] == request["positionKey"]), None)
        index_token = market_index[candidate["market"].lower()]
        decision_asset = symbol_by_token[index_token.lower()]
        row = {key: candidate[key] for key in ("decision_id", "episode_id", "account", "market", "index_symbol")}
        row.update(candidate["inputs"])
        row.update({"account": row["account"].lower(), "protocol": "v2", "chain_id": 42161,
                    "position_key": request["positionKey"],
                    "requested_size_delta_usd_raw": request["sizeDeltaUsd"],
                    "decision_definition": "audited original submission of subsequently executed increase; no intervening amendments",
                    "request_source_id": ORDER_PREFIX + request["id"],
                    "selected_prior_state_source_id": POSITION_PREFIX + selected["id"] if selected else None,
                    "concurrent_position_state_source_ids": sorted(POSITION_PREFIX + item["id"] for item in previous),
                    "gross_stored_account_size_usd_raw": str(sum(int(item["sizeInUsd"]) for item in previous)),
                    "stored_collateral_by_token_json": canonical(sum_collateral(previous)),
                    "other_open_position_count": len(previous) - bool(selected),
                    "complete_indexed_extraction": True,
                    "reconstructed_position_sizes": not ambiguous,
                    "reconstructed_defined_account_exposure": not ambiguous,
                    "ambiguous_same_second_account_action": ambiguous,
                    "account_boundary": EXPOSURE_SCOPE,
                    "cross_version_exposure_verified": False,
                    "historical_rules_and_costs_supported": False,
                    "continuous_price_path_supported": False,
                    "reconciled_account_capital": False,
                    "index_token": index_token, "decision_asset": decision_asset,
                    "decision_asset_in_btc_eth_cohort": decision_asset in ("BTC", "ETH"),
                    "audit_case_only": True, "representative_training_cohort": False,
                    "full_experiment_ready": False, "origin": ORIGIN})
        # Forward identifiers/labels and execution state live only in outcomes.
        candidates.append(row)
        outcome = candidate["observed_outcome"]
        execution_time = candidate["provenance"]["observed_execution_timestamp"]
        assessment_time = outcome["assessment_timestamp"]
        episode_events = [event for event in orders if event["episode"] == candidate["episode_id"]
                          and event["eventName"] == "OrderExecuted"
                          and execution_time < event["timestamp"] <= assessment_time]
        outcomes.append({"decision_id": row["decision_id"], "episode_id": row["episode_id"],
                         "definition": outcome["definition"], "observed_or_censored": "observed_terminal",
                         "window_start_timestamp": execution_time,
                         "window_end_timestamp": assessment_time,
                         "matured_at_event_timestamp": assessment_time,
                         "historical_publication_available_at": None,
                         "availability_convention": "terminal event time is retrospective maturity; actual publication time unknown",
                         "intervening_execution_count_including_terminal": len(episode_events),
                         "position_liquidated": outcome["position_liquidated"],
                         "execution_source_id": ORDER_PREFIX + candidate["provenance"]["execution_event_id"],
                         "terminal_source_id": ORDER_PREFIX + candidate["provenance"]["terminal_event_id"],
                         "adequate_terminal_outcome_followup": True,
                         "fixed_horizon_outcome": False, "counterfactual_outcome": None,
                         "origin": ORIGIN})
        chart_rows = [item for item in charts if item["symbol"] == decision_asset
                      and item["episode"] == row["episode_id"]]
        period = min(item["period_seconds"] for item in chart_rows)
        demo = join_completed_candles(chart_rows, cutoff, period)
        oracle, age, fresh = latest_oracle(oracles, index_token, cutoff, period)
        demo.update({"decision_id": row["decision_id"], "information_cutoff_timestamp": cutoff,
                     "index_symbol": row["index_symbol"], "index_token": index_token,
                     "prior_selected_size_usd_raw": selected["sizeInUsd"] if selected else "0",
                     "prior_selected_size_tokens_raw": selected["sizeInTokens"] if selected else "0",
                     "prior_selected_collateral_amount_raw": selected["collateralAmount"] if selected else "0",
                     "collateral_token": request["initialCollateralTokenAddress"],
                     "index_oracle_source_id": oracle["source_id"] if oracle else None,
                     "index_oracle_age_seconds": age, "index_oracle_fresh_under_demo_tolerance": fresh,
                     "unrealised_gross_pnl_proxy_usd": None,
                     "pnl_proxy_semantics": "min bound for long, max for short; stored token exposure minus notional, excluding impact and all costs",
                     "account_equity_usd": None, "margin_buffer_usd": None,
                     "accrued_costs_usd": None, "origin": ORIGIN})
        if selected and fresh:
            raw_price = oracle["min_price_raw"] if selected["isLong"] else oracle["max_price_raw"]
            sign = 1 if selected["isLong"] else -1
            gross_raw = sign * (int(selected["sizeInTokens"]) * int(raw_price) - int(selected["sizeInUsd"]))
            demo["unrealised_gross_pnl_proxy_usd"] = builder.usd(gross_raw)
        elif not selected:
            demo["unrealised_gross_pnl_proxy_usd"] = "0"
        features.append(demo)

    # These tables retain observations/checkpoints, not fictitious effective
    # intervals. In particular rule evidence must never be carried indefinitely.
    rules = evidence.rows(".local/gmx-recovery/rules-charges/rule-observations.json")
    for row in rules:
        if row.get("log_index") == -1:
            row["log_index"] = None
            row["ordering_basis"] = "direct transaction input; not a log"
        else:
            row["ordering_basis"] = "observed setting event"
        row["effective_until_block"] = None
        row["complete_rule_history"] = False
        row["protocol"] = "v2"
    charges = evidence.rows(".local/gmx-recovery/rules-charges/accrual-periods.json")
    for row in charges:
        row["protocol"] = "v2"
        row["charge_path_between_checkpoints_known"] = False
    funding_relative = ".local/gmx-recovery/accounts/initial-funding-balances.json"
    funding = []
    account_by_case = {row["recovery_account_case"]: row["account"].lower() for row in history}
    for case, value in read_json(reference_root / funding_relative).items():
        for i, row in enumerate(value["balances"]):
            funding.append(dict(row, account=account_by_case[case], account_case=case,
                                before_timestamp=value["before_timestamp"], scope=value["scope"],
                                full_account_equity_verified=False,
                                **evidence.provenance(funding_relative, i)))

    # Record every independent evidence input used by the existing builder too.
    for item in history_notes["sources"] + audit["summary.json"]["sources"]:
        evidence.provenance(item["path"])
    outputs = {
        "tables/reference_evidence/position_events.parquet": positions,
        "tables/reference_evidence/orders.parquet": orders,
        "tables/reference_evidence/candles.parquet": charts,
        "tables/reference_evidence/oracle_observations.parquet": oracles,
        "tables/reference_evidence/market_definitions.parquet": markets,
        "tables/reference_evidence/risk_parameter_observations.parquet": rules,
        "tables/reference_evidence/charge_checkpoints.parquet": charges,
        "tables/reference_evidence/credited_funding_anchors.parquet": funding,
        "derived/reference_evidence/position_lifecycles.parquet": lifecycles,
        "derived/reference_evidence/account_state_intervals.parquet": intervals,
        "derived/reference_evidence/position_holding_intervals.parquet": holdings,
        "derived/reference_evidence/gate_candidates.parquet": candidates,
        "derived/reference_evidence/observed_outcomes.parquet": outcomes,
        "derived/reference_evidence/features_demo.parquet": features,
        "derived/reference_evidence/coverage.parquet": coverage_rows(charts, oracles),
    }
    manifest = {
        "schema_version": 1, "status": "complete_selected_reference_slice",
        "origin": ORIGIN, "offline_rebuild": True,
        "reference_root": str(reference_root), "full_population_complete": False,
        "source_identity_for_deduplication": {"position_events": POSITION_PREFIX + "<source id>",
                                              "orders": ORDER_PREFIX + "<source id>"},
        "origin_is_provenance_not_a_distinct_trade": True,
        "history_scope": history_notes["scope"], "account_boundary": EXPOSURE_SCOPE,
        "history_validation": history_notes, "descriptive_counts": descriptive,
        "eligibility": {"complete_selected_indexed_accounts": 4,
                        "reconstructed_position_size_events": 8069,
                        "inferred_lifecycles": 3427,
                        "observed_closed_lifecycles": 3422,
                        "censored_open_lifecycles": 5,
                        "audited_gate_candidates": 7,
                        "btc_eth_audited_gate_candidates": sum(r["decision_asset_in_btc_eth_cohort"] for r in candidates),
                        "full_experiment_ready_candidates": 0,
                        "reconciled_account_capital_accounts": 0,
                        "verified_complete_cross_version_accounts": 0,
                        "preserved_chart_rows": 6071, "conventional_screen_flagged_but_retained": 6},
        "feature_formulas": {"lookback": "six completed close observations at each episode's genuinely returned native cadence",
                             "recent_return": "last close / first close - 1",
                             "moving_average_distance": "last close / arithmetic mean of six closes - 1",
                             "realised_volatility": "sample standard deviation (ddof=1) of five consecutive log returns; not annualised",
                             "freshness": "one native candle period for demo candle/oracle joins; not a selected monitor cadence",
                             "missing": "null for insufficient/gapped/stale observations; no interpolation",
                             "availability": "strictly earlier completed candle/block event; historical publication delay remains unknown"},
        "limitations": ["Four selected audit accounts are not a representative BTC/ETH sample.",
                        "Size recurrence and observed collateral states do not certify collateral cash-flow or equity reconciliation.",
                        "Account intervals describe post-block V2 exposure; unresolved within-block order is not invented.",
                        "No continuous oracle path, complete historical rules, or account equity is certified.",
                        "Five open lifecycles remain censored at their individual case cutoffs.",
                        "Future execution/outcome fields are separate from request-time candidate inputs.",
                        "A retrospective oracle-bound gross PnL proxy excludes price impact, accrued charges and capital flows."],
        "sources": sorted(evidence.files.values(), key=lambda value: value["path"]),
        "implementation_sha256": file_hash(Path(__file__)),
        "builder_sha256": file_hash(Path(__file__).with_name("gmx_experiment_evidence.py")),
        "files": {},
    }
    for path, rows in outputs.items():
        manifest["files"][path] = write_parquet(data_root / path, rows)
    manifest["parquet_bytes"] = sum(item["bytes"] for item in manifest["files"].values())
    # Manifest is committed last. A failed rebuild never claims to be complete.
    atomic_json(manifest_path, manifest)
    write_demo_report(data_root, manifest, candidates, features)
    return manifest


def write_demo_report(data_root, manifest, candidates, features):
    """Small human-readable result and copyable DuckDB queries, no data copy."""
    from datetime import datetime, timezone
    by_id = {row["decision_id"]: row for row in features}
    lines = ["# Verified GMX reference slice: offline preparation", "",
             "This is the preserved four-account evidence slice. Population collection remains a separate task. "
             "The 8,069 position changes reconstruct 3,427 lifecycles: 3,422 observed closes and five censored open positions. "
             "All position-size transitions reconcile exactly; full account equity and historical constraint replay remain unsupported.", "",
             f"The 15 Zstandard Parquet tables occupy {manifest['parquet_bytes']:,} bytes. "
             "All 6,071 chart rows remain present, including six out-of-range opens that match their preceding closes. "
             "The 2,888 oracle observations remain distinct from chart context.", "",
             "Account state is recorded after each observed block, giving 8,065 intervals, including 5,430 with open exposure. "
             "Their scope is the selected address's indexed Arbitrum V2 position portfolio. "
             "Collateral amounts are separate by token and do not establish account capital.", "",
             "## Trailing feature demonstration", "",
             "The seven audited increases remain grouped by account and lifecycle. Only two are BTC/ETH decisions. "
             "This illustrative calculation uses six completed closes at the native candle resolution, with no later execution or incomplete candle input. "
             "The lookback and one-period freshness tolerance are demo choices. They do not select an experiment horizon or monitor cadence. "
             "Actual historical publication latency remains unknown.", "",
             "| Request UTC | Asset | Other open positions | Candle minutes | Latest candle age (s) | Six-close return | MA distance | Log-return volatility |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for candidate in sorted(candidates, key=lambda row: row["information_cutoff_timestamp"]):
        feature = by_id[candidate["decision_id"]]
        numbers = []
        for name in ("stat_recent_return", "stat_moving_average_distance", "stat_realised_log_return_volatility"):
            value = feature[name]
            numbers.append(f"{value:.6f}" if value is not None else "missing")
        timestamp = datetime.fromtimestamp(candidate["information_cutoff_timestamp"], timezone.utc).isoformat()
        lines.append(f"| {timestamp} | {candidate['decision_asset']} | {candidate['other_open_position_count']} | "
                     f"{feature['period_seconds'] // 60} | {feature['latest_candle_age_seconds']} | " + " | ".join(numbers) + " |")
    lines.extend(["", "Recent return is last/first close minus one; MA distance is last/mean(close) minus one; "
                  "volatility is the unannualised sample standard deviation of five consecutive log returns. "
                  "The feature table also preserves exact selected position size, token quantity and collateral. "
                  "Where a preceding index oracle passes the stated age tolerance, it contains a gross unrealised PnL proxy that excludes impact and charges. "
                  "Account equity, margin buffer and unobserved accrued costs remain null.", "",
                  "## Query the local files", "",
                  f"Run DuckDB with its working directory set to `{data_root}`. Monetary raw values are strings; "
                  "keep exact integer calculations in Python rather than casting uint256 values to BIGINT or DOUBLE.", "", "```sql",
                  "SET memory_limit = '4GB';", "SET temp_directory = 'work/duckdb';",
                  "SELECT recovery_account_case, count(*) AS events,", "       count(DISTINCT inferred_lifecycle_id) AS lifecycles",
                  "FROM read_parquet('tables/reference_evidence/position_events.parquet')", "GROUP BY recovery_account_case;", "",
                  "SELECT c.decision_id, c.information_cutoff_timestamp, c.decision_asset,",
                  "       c.other_open_position_count, f.latest_candle_age_seconds, f.stat_recent_return",
                  "FROM read_parquet('derived/reference_evidence/gate_candidates.parquet') c",
                  "JOIN read_parquet('derived/reference_evidence/features_demo.parquet') f USING (decision_id)",
                  "ORDER BY c.information_cutoff_timestamp;", "",
                  "SELECT lifecycle_id, account, opened_timestamp, censored_at_timestamp",
                  "FROM read_parquet('derived/reference_evidence/position_lifecycles.parquet')",
                  "WHERE NOT observed_closed;", "```", "",
                  "Future labels are in `derived/reference_evidence/observed_outcomes.parquet`, separately keyed by decision. "
                  "Do not indiscriminately join that table into model inputs. The source and output hashes, formulas, schema columns "
                  "and independent eligibility counts are recorded in `manifests/reference-preparation.json`. "
                  "For unioning fresh collection with this slice, deduplicate by source_id; origin is provenance, not another trade.", ""])
    path = data_root / "reports/reference-demo.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--reference-root", required=True, type=Path)
    args = parser.parse_args()
    manifest = prepare(args.data_root, args.reference_root)
    print(json.dumps({"manifest": str(args.data_root / "manifests/reference-preparation.json"),
                      "parquet_bytes": manifest["parquet_bytes"],
                      "eligibility": manifest["eligibility"]}, indent=2))


if __name__ == "__main__":
    main()
