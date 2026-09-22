"""Prepare the frozen, bounded V1 audit as typed Parquet without network access.

The caller holds the dataset lock and enforces capacity before invoking
prepare_v1_reference. This module never imports the frozen audit scripts because
some have acquisition or writes at module scope. Raw evidence stays read-only.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import os
from pathlib import Path

import gmx_local_v1 as v1

ORIGIN = "verified-v1-reference-handoff-2026-09-14"
AUDIT = ".local/gmx-audit/v1"
MARKETS = ".local/gmx-recovery/market-paths"
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
MONEY_FIELDS = {"usd_deposits", "usd_payouts", "total_fee_usd", "inferred_funding_fee_usd",
                "realised_pnl_usd", "usd_conservation_residual", "collateral_deposit_raw",
                "collateral_payout_raw", "size_before", "size_delta", "size_after",
                "stored_collateral_before", "stored_collateral_after", "fee_usd",
                "pnl_change", "usd_deposit", "usd_payout"}


def _hash(path):
    out = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            out.update(chunk)
    return out.hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _int(value):
    return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z") if value is not None else None


def _native_id(log):
    return f"{log['transactionHash'].lower()}:{_int(log['logIndex'])}"


def _source_id(log):
    return "rpc_logs:42161:v1:vaultLogs:" + _native_id(log)


def _economic_strings(row):
    return {key: str(value) if key in MONEY_FIELDS and value is not None else value for key, value in row.items()}


class Evidence:
    def __init__(self, root, data_root):
        self.root = Path(root).resolve()
        self.data_root = Path(data_root).resolve()
        self.root.relative_to(self.data_root)
        self.sources = {}

    def provenance(self, relative, index=None):
        path = self.root / relative
        if relative not in self.sources:
            self.sources[relative] = {"path": str(path.relative_to(self.data_root)),
                                      "bytes": path.stat().st_size, "sha256": _hash(path)}
        item = self.sources[relative]
        return {"origin": ORIGIN, "source_ref": item["path"], "source_sha256": item["sha256"],
                "source_row_index": index}

    def read(self, relative):
        self.provenance(relative)
        return json.loads((self.root / relative).read_text())


def _atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w") as stream:
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _parquet(path, rows):
    import pyarrow as pa
    import pyarrow.parquet as pq

    path.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted({key for row in rows for key in row})
    arrays = {}
    for key in keys:
        values = [row.get(key) for row in rows]
        if all(value is None for value in values):
            arrays[key] = pa.array(values, type=pa.string())
        else:
            arrays[key] = pa.array(values)
    table = pa.table(arrays).replace_schema_metadata({
        b"origin": ORIGIN.encode(), b"protocol": b"v1", b"chain_id": b"42161",
        b"account_boundary": b"selected observed positions and Vault transfer context, not full account equity",
        b"monetary_storage": b"exact integer/decimal strings, with explicit units; null stays unknown",
    })
    temporary = path.with_suffix(path.suffix + ".tmp")
    pq.write_table(table, temporary, compression="zstd", row_group_size=65536,
                   use_dictionary=True, write_statistics=True)
    with temporary.open("rb") as stream:
        os.fsync(stream.fileno())
    if pq.ParquetFile(temporary).read().to_pylist() != table.to_pylist():
        raise ValueError("Lossless Parquet round trip failed: " + str(path))
    sha = _hash(temporary)
    if path.exists() and _hash(path) == sha:
        temporary.unlink()
    else:
        os.replace(temporary, path)
    return {"rows": len(rows), "bytes": path.stat().st_size, "sha256": sha,
            "compression": "zstd", "columns": keys,
            "column_types": {field.name: str(field.type) for field in table.schema}}


def _source_material(evidence):
    """Verify existing acquisition ledger and recover exact retained headers."""
    ledger = evidence.read(AUDIT + "/evidence/request-ledger.json")
    validated = 0
    for entry in ledger:
        if entry.get("outcome") != "complete":
            continue
        relative = AUDIT + "/evidence/" + entry["response_file"]
        evidence.provenance(relative)
        source = evidence.sources[relative]
        if source["bytes"] != entry["bytes_read"] or source["sha256"] != entry["response_sha256"]:
            raise ValueError("Frozen request response checksum mismatch: " + relative)
        validated += 1
    if validated != 78:
        raise ValueError(f"Expected 78 verified V1 audit responses, found {validated}")
    headers, receipts = {}, {}
    for entry in ledger:
        if entry.get("outcome") != "complete" or not isinstance(entry.get("payload"), list):
            continue
        methods = {item["id"]: item["method"] for item in entry["payload"]}
        if not set(methods.values()) & {"eth_getBlockByNumber", "eth_getTransactionReceipt"}:
            continue
        relative = AUDIT + "/evidence/" + entry["response_file"]
        for index, item in enumerate(evidence.read(relative)):
            result = item.get("result")
            if not isinstance(result, dict):
                continue
            method = methods.get(item["id"])
            if method == "eth_getBlockByNumber":
                key = result["hash"].lower()
                value = {"block_number": _int(result["number"]), "block_hash": key,
                         "timestamp": _int(result["timestamp"]),
                         **evidence.provenance(relative, index)}
                if key in headers and (headers[key]["block_number"], headers[key]["timestamp"]) != (value["block_number"], value["timestamp"]):
                    raise ValueError("Conflicting retained block headers")
                headers.setdefault(key, value)
            elif method == "eth_getTransactionReceipt":
                if _int(result["status"]) != 1:
                    raise ValueError("Reference transaction receipt is not successful")
                receipts.setdefault(result["transactionHash"].lower(), (result, evidence.provenance(relative, index)))
    if len(headers) != 189 or len(receipts) != 187:
        raise ValueError("Retained header/receipt counts differ from V1 audit")
    # Hash the interpretation evidence too; do not execute frozen scripts.
    for relative in ("report.md", "audit.py", "audit-summary.json", "offline-validation.json",
                     "evidence/vault-indexed-abi.response.json", "evidence/full-signatures.json",
                     "evidence/Vault-verified.sol"):
        evidence.provenance(AUDIT + "/" + relative)
    return headers, receipts, validated


def _events(evidence, headers):
    summary = evidence.read(AUDIT + "/audit-summary.json")
    if summary.get("failures") or summary["total_checks"] != 4861:
        raise ValueError("Frozen V1 accounting report is not the verified expected audit")
    paths = sorted((evidence.root / AUDIT / "evidence").glob("logs-*.response.json"))
    logs, raw_index = [], {}
    cursor = 24000000
    for path in paths:
        lo, hi = map(int, path.name.removeprefix("logs-").split(".")[0].split("-"))
        if lo != cursor:
            raise ValueError("Main V1 ranges have a gap or overlap")
        cursor = hi + 1
        relative = str(path.relative_to(evidence.root))
        body = evidence.read(relative)
        if len(body) != 1 or "result" not in body[0]:
            raise ValueError("Unexpected V1 RPC log response")
        v1.validate_logs({}, body[0]["result"], lo, hi + 1)
        for index, raw in enumerate(body[0]["result"]):
            identity = _native_id(raw)
            if identity in raw_index:
                raise ValueError("Duplicate main Vault log")
            raw_index[identity] = raw
            logs.append((raw, evidence.provenance(relative, index), "continuous-main-window"))
    if cursor != 24010000 or len(logs) != summary["log_count"] or len(logs) != 6448:
        raise ValueError("Main V1 log count/range disagrees with retained audit")
    base_episode_rel = AUDIT + "/evidence/complete-episodes.json"
    liquidation_rel = AUDIT + "/evidence/liquidation-complete-episodes.json"
    episodes = evidence.read(base_episode_rel)
    for item in episodes:
        item["selection"] = "main_window_open_to_close"
    additional = evidence.read(liquidation_rel)
    if len(episodes) != 81 or len(additional) != 1:
        raise ValueError("Incorrect complete episode inventory")
    episodes += additional
    required = {_native_id(event["raw"]): event["raw"] for episode in additional for event in episode["events"]
                if _native_id(event["raw"]) not in raw_index}
    # Find the two earlier source logs in original lookback responses, preserving
    # their source files. Do not create raw events from reconstructed summaries.
    for path in sorted((evidence.root / AUDIT / "evidence").glob("liq-lookback-*.response.json")):
        relative = str(path.relative_to(evidence.root))
        lo, hi = map(int, path.name.removeprefix("liq-lookback-").split(".")[0].split("-"))
        body = evidence.read(relative)[0]["result"]
        v1.validate_logs({}, body, lo, hi + 1)
        for index, raw in enumerate(body):
            identity = _native_id(raw)
            if identity not in required:
                continue
            if raw != required[identity]:
                raise ValueError("Liquidation opening evidence differs from source response")
            raw_index[identity] = raw
            logs.append((raw, evidence.provenance(relative, index), "selected-liquidation-opening-context"))
            del required[identity]
    if required or len(logs) != 6450:
        raise ValueError("Expected two recovered opening/update logs plus main 6448")
    rows, normalized_index = [], {}
    for raw, provenance, selection in logs:
        row = v1.normalize_log({"scope": selection}, raw)
        if row["abi_status"] != "matched-retained-historical-signature":
            raise ValueError("Reference log did not match retained ABI")
        header = headers.get(raw["blockHash"].lower())
        if header and header["block_number"] != _int(raw["blockNumber"]):
            raise ValueError("Header hash matched with inconsistent block number")
        row.update({**provenance, "source_id": _source_id(raw), "source_entity_id": _native_id(raw),
                    "protocol_version": "v1", "account_canonical": row.get("account"),
                    "reference_selection": selection, "timestamp": header["timestamp"] if header else None,
                    "timestamp_utc": _iso(header["timestamp"]) if header else None,
                    "timestamp_status": "retained-matching-block-header" if header else "not-retained-for-this-block",
                    "timestamp_source_ref": header["source_ref"] if header else None,
                    "timestamp_source_sha256": header["source_sha256"] if header else None,
                    "native_log_identity": f"42161:{_native_id(raw)}", "raw_rpc_block_timestamp": raw.get("blockTimestamp"),
                    "complete_defined_account_exposure": False, "historical_rules_complete": False})
        rows.append(row)
        normalized_index[_native_id(raw)] = row
    main_counts = Counter(row["event_name"] for row in rows if row["reference_selection"] == "continuous-main-window")
    if dict(main_counts) != summary["event_counts"]:
        raise ValueError("Decoded event inventory differs from prior audit")
    rows.sort(key=lambda row: (row["blockNumber"], row["transactionIndex"], row["logIndex"]))
    return rows, normalized_index, episodes, summary


def _episode_tables(evidence, events, episode_defs):
    raw_accounting = evidence.read(AUDIT + "/episodes.json")
    accounting = {(row["key"], row["selection"], row["start_block"], row["end_block"]): row for row in raw_accounting}
    lifecycles, anchors, outcomes, membership = [], [], [], {}
    for index, episode in enumerate(episode_defs):
        ordered = sorted(episode["events"], key=lambda event: (_int(event["raw"]["blockNumber"]), _int(event["raw"]["transactionIndex"]), _int(event["raw"]["logIndex"])))
        opening, terminal = events[_native_id(ordered[0]["raw"])], events[_native_id(ordered[-1]["raw"])]
        if opening["event_name"] != "IncreasePosition" or terminal["event_name"] not in ("ClosePosition", "LiquidatePosition"):
            raise ValueError("Expected observed opening and terminal event")
        after = events[_native_id(ordered[1]["raw"])]
        if after["event_name"] != "UpdatePosition" or after["transactionHash"] != opening["transactionHash"] or after["size"] != opening["sizeDelta"]:
            raise ValueError("Opening does not have the verified zero-size anchor")
        lifecycle = "42161:v1:" + episode["key"] + ":" + opening["source_entity_id"]
        identity = (episode["key"], episode["selection"], episode["start_block"], episode["end_block"])
        old = accounting.pop(identity)
        is_liquidation = terminal["event_name"] == "LiquidatePosition"
        if not is_liquidation and int(old["usd_conservation_residual"]) != 0:
            raise ValueError("Ordinary episode USD ledger residual is nonzero")
        for event in ordered:
            key = _native_id(event["raw"])
            if key in membership:
                raise ValueError("One native event assigned to multiple lifecycles")
            membership[key] = lifecycle
        base = {"lifecycle_id": lifecycle, "chain_id": 42161, "protocol_version": "v1",
                "account": episode["account"], "position_key": episode["key"],
                "index_token": episode["indexToken"], "collateral_token": episode["collateralToken"],
                "is_long": episode["isLong"], "reference_selection": episode["selection"],
                "opening_source_id": opening["source_id"], "terminal_source_id": terminal["source_id"],
                "opened_block": opening["blockNumber"], "terminal_block": terminal["blockNumber"],
                "opened_timestamp": opening["timestamp"], "terminal_timestamp": terminal["timestamp"],
                "known_position_opening": True, "observed_terminal": True, "position_liquidated": is_liquidation,
                "whole_account_equity_verified": False, "complete_account_exposure": False,
                "continuous_risk_path_supported": False, "historical_rules_supported": False,
                **evidence.provenance(AUDIT + "/episodes.json", raw_accounting.index(old))}
        row = {**_economic_strings(old), **base,
               "accounting_interpretation": "verified-selected-position-audit; internal-USD-ledger-and-token-rounding-checks",
               "usd_scale": 30, "ordinary_close_usd_ledger_applicable": not is_liquidation,
               "ordinary_close_usd_ledger_residual_zero": True if not is_liquidation else None,
               "liquidation_realised_pnl_is_not_full_loss": is_liquidation,
               "fee_parameter_status": "10bps-inferred-and-checked-not-historical-storage-read"}
        lifecycles.append(row)
        anchors.append({"lifecycle_id": lifecycle, "position_key": episode["key"], "account": episode["account"],
                        "anchor_source_id": after["source_id"], "opening_source_id": opening["source_id"],
                        "anchor_block": after["blockNumber"], "anchor_timestamp": after["timestamp"],
                        "pre_open_size_raw": "0", "pre_open_collateral_raw": "0",
                        "post_open_size_raw": after["size"], "post_open_collateral_raw": after["collateral"],
                        "entry_funding_rate_raw": after["entryFundingRate"], "funding_denominator": "1000000",
                        "basis": "observed-increase-and-poststate-with-matching-contract-accounting",
                        "whole_account_flat": None, "account_starting_cash": None,
                        "independent_historical_storage_anchor": False, "origin": ORIGIN})
        outcomes.append({"lifecycle_id": lifecycle, "terminal_source_id": terminal["source_id"],
                         "outcome_definition": "observed-terminal-under-actual-trader-actions",
                         "observed_or_censored": "observed_terminal", "position_liquidated": is_liquidation,
                         "window_start_timestamp": opening["timestamp"], "window_end_timestamp": terminal["timestamp"],
                         "matured_at_event_timestamp": terminal["timestamp"], "historical_publication_available_at": None,
                         "stored_realised_pnl_usd_raw": str(old["realised_pnl_usd"]),
                         "liquidation_loss_not_equal_to_stored_realised_pnl": is_liquidation,
                         "payout_to_trader_usd_from_internal_ledger_raw": str(old["usd_payouts"]),
                         "fixed_horizon_label": False, "counterfactual_label": False, "origin": ORIGIN})
    if accounting or len(lifecycles) != 82 or sum(row["position_liquidated"] for row in lifecycles) != 1:
        raise ValueError("Episode accounting linkage/count mismatch")
    return lifecycles, anchors, outcomes, membership


def _accounting_tables(evidence, events, membership, receipts):
    actions = []
    transfers = {}
    for index, original in enumerate(evidence.read(AUDIT + "/actions.json")):
        reference = original["ref"]
        key = f"{reference['tx'].lower()}:{reference['log']}"
        event = events[key]
        if event["blockNumber"] != reference["block"] or event["event_name"] != original["action"]:
            raise ValueError("Accounting action has a mismatched native event")
        if event["timestamp"] != v1.epoch(original["time"]):
            raise ValueError("Action timestamp does not match its retained header")
        receipt, receipt_source = receipts[reference["tx"].lower()]
        cash = original["cash"]
        row = {key: value for key, value in original.items() if key not in ("ref", "cash")}
        row = _economic_strings(row)
        row.update({"lifecycle_id": membership[key], "action_source_id": event["source_id"],
                    "chain_id": 42161, "protocol_version": "v1", "block_number": event["blockNumber"],
                    "transaction_hash": event["transactionHash"], "transaction_index": event["transactionIndex"],
                    "log_index": event["logIndex"], "timestamp": event["timestamp"],
                    "cash_input_token_raw": str(cash["inputRaw"]), "cash_output_token_raw": str(cash["outputRaw"]),
                    "cash_output_is_trader_receipt": original["action"] != "LiquidatePosition",
                    "cash_context_json": _json(cash), "usd_scale": 30,
                    "inferred_funding_denominator": "1000000",
                    "receipt_source_ref": receipt_source["source_ref"], "receipt_source_sha256": receipt_source["source_sha256"],
                    "accounting_scope": "selected-position-USD-ledger; token-Vault-flow-context",
                    "historical_fee_parameter_independently_read": False,
                    "independent_dollar_settlement_observed": False, "whole_account_equity_verified": False,
                    **evidence.provenance(AUDIT + "/actions.json", index)})
        actions.append(row)
        by_index = {_int(log["logIndex"]): log for log in receipt["logs"]}
        for transfer in cash["transfers"]:
            raw = by_index[transfer["log"]]
            if (raw["address"].lower() != original["collateral_token"].lower()
                    or raw["topics"][0].lower() != TRANSFER_TOPIC
                    or "0x" + raw["topics"][1][-40:].lower() != transfer["sender"].lower()
                    or "0x" + raw["topics"][2][-40:].lower() != transfer["receiver"].lower()
                    or _int(raw["data"]) != int(transfer["amount"])):
                raise ValueError("Accounting cash movement disagrees with original receipt")
            identity = f"42161:{_native_id(raw)}"
            value = {"native_log_identity": identity, "chain_id": 42161, "protocol_version": "v1",
                     "transaction_hash": raw["transactionHash"], "transaction_index": _int(raw["transactionIndex"]),
                     "block_number": _int(raw["blockNumber"]), "block_hash": raw["blockHash"],
                     "log_index": _int(raw["logIndex"]), "token": raw["address"].lower(),
                     "sender": transfer["sender"], "receiver": transfer["receiver"],
                     "amount_raw": str(transfer["amount"]), "token_decimals": cash["token_decimals"],
                     "decimals_provenance": cash["decimals_provenance"],
                     "timestamp": event["timestamp"], "linked_action_source_ids": [event["source_id"]],
                     "movement_scope": "observed-collateral-token-Transfer-log; may-pay-router-or-liquidator",
                     "not_a_complete_account_cash_ledger": True, **receipt_source}
            if identity in transfers:
                old = transfers[identity]
                if any(old[field] != value[field] for field in ("token", "sender", "receiver", "amount_raw")):
                    raise ValueError("Conflicting duplicate transfer identity")
                old["linked_action_source_ids"] = sorted(set(old["linked_action_source_ids"] + [event["source_id"]]))
            else:
                transfers[identity] = value
    if len(actions) != 178:
        raise ValueError("Expected 178 verified accounting action records")
    liquidations = []
    for index, original in enumerate(evidence.read(AUDIT + "/liquidations.json")):
        event = events[_native_id(original["event"]["raw"])]
        fee = events[_native_id(original["fee"]["raw"])]
        liquidations.append({"liquidation_source_id": event["source_id"], "position_key": event["key"],
                             "account": event["account"], "is_long": event["isLong"],
                             "index_token": event["indexToken"], "collateral_token": event["collateralToken"],
                             "timestamp": event["timestamp"], "block_number": event["blockNumber"],
                             "stored_size_usd_raw": event["size"], "stored_collateral_usd_raw": event["collateral"],
                             "stored_realised_pnl_usd_raw": event["realisedPnl"], "liquidation_mark_price_raw": event["markPrice"],
                             "collected_fee_source_id": fee["source_id"], "collected_fee_usd_raw": fee["feeUsd"],
                             "collected_fee_token_raw": fee["feeTokens"],
                             "receipt_success": original["receipt_success"],
                             "observed_opening_in_lookback": original["observed_opening_in_lookback"],
                             "lifecycle_id": membership.get(event["source_entity_id"]),
                             "liquidator_transfers_json": _json(original["transfers"]),
                             "stored_realised_pnl_not_complete_liquidation_loss": True,
                             "continuous_margin_path_supported": False,
                             **evidence.provenance(AUDIT + "/liquidations.json", index)})
    if len(liquidations) != 11 or sum(row["observed_opening_in_lookback"] for row in liquidations) != 1:
        raise ValueError("Incorrect liquidation observation/opening counts")
    return actions, sorted(transfers.values(), key=lambda row: (row["block_number"], row["transaction_index"], row["log_index"])), liquidations


def _early_prices(evidence):
    day_relative = MARKETS + "/v1-03-btc-eth-old-day-and-sentinels.response"
    prior_relative = MARKETS + "/v1-09-prior-prices-hourly-funding.response"
    day = evidence.read(day_relative)
    prior = evidence.read(prior_relative)
    if day.get("errors") or prior.get("errors"):
        raise ValueError("Original early price response has GraphQL errors")
    originals = {}
    for symbol in ("btc", "eth"):
        for raw in day["data"][symbol + "_chainlinkPrices_day"]:
            originals[raw["id"]] = (raw, day_relative)
        for raw in prior["data"][symbol + "Prior"]:
            originals[raw["id"]] = (raw, prior_relative)
    prices = []
    for index, original in enumerate(evidence.read(MARKETS + "/v1-price-observations.json")):
        if original["period"] != "any" or original["token"] not in v1.TOKENS.values():
            raise ValueError("Unexpected early V1 price series")
        raw, raw_relative = originals[original["id"]]
        if any(raw[field] != original[field] for field in v1.PRICE_FIELDS):
            raise ValueError("Prepared early price differs from original GraphQL response")
        upstream = evidence.provenance(raw_relative)
        with localcontext() as context:
            context.prec = 80
            if Decimal(original["value"]) / Decimal(10**8) != Decimal(original["price_usd"]):
                raise ValueError("Retained Chainlink price scale mismatch")
        row = {**original, "source_entity": "chainlinkPrices",
               "source_id": "graph:42161:v1:chainlinkPrices:" + original["id"],
               "source_entity_id": original["id"], "chain_id": 42161, "protocol_version": "v1",
               "value": str(original["value"]), "value_decimals": 8,
               "source_timestamp_unit": "seconds", "historical_publication_available_at": None,
               "resolution": "irregular-indexed-token-second-observations",
               "oracle_interpretation": "legacy-Chainlink-input-not-final-Vault-min-max",
               "same_second_overwrite_possible": True,
               "pre_study_anchor": original["timestamp"] < 1631491200,
               "upstream_response_ref": upstream["source_ref"], "upstream_response_sha256": upstream["source_sha256"],
               **evidence.provenance(MARKETS + "/v1-price-observations.json", index)}
        prices.append(row)
    if len(prices) != 88 or len({row["source_id"] for row in prices}) != 88 or sum(row["pre_study_anchor"] for row in prices) != 2:
        raise ValueError("Expected 86 early prices plus two preceding anchors")
    summary = evidence.read(MARKETS + "/v1-summary.json")
    for symbol, count in (("BTC", 33), ("ETH", 53)):
        if sum(row["symbol"] == symbol and not row["pre_study_anchor"] for row in prices) != count:
            raise ValueError("Early-price symbol counts disagree with audit")
    buckets = []
    for symbol, value in sorted(summary["tokens"].items()):
        row = dict(value["daily_funding"])
        if day["data"][symbol + "_funding_day"] != [row]:
            raise ValueError("Prepared funding bucket differs from original response")
        row.update({"source_id": "graph:42161:v1:fundingRates:" + row["id"],
                    "source_entity_id": row["id"], "source_entity": "fundingRates",
                    "chain_id": 42161, "protocol_version": "v1", "symbol": symbol.upper(),
                    "startFundingRate": str(row["startFundingRate"]), "endFundingRate": str(row["endFundingRate"]),
                    "funding_denominator": "1000000", "historical_publication_available_at": None,
                    "timestamp_semantics": "day-bucket; endpoints-rounded-down-to-hour",
                    "exact_event_time_available": False, "eligible_exact_accrual_path": False,
                    **evidence.provenance(MARKETS + "/v1-summary.json")})
        buckets.append(row)
    # Provenance for the interpretation and original responses, not just derived rows.
    for path in sorted((evidence.root / MARKETS).glob("v1-*.request.json")):
        evidence.provenance(str(path.relative_to(evidence.root)))
        response = path.with_name(path.name.replace(".request.json", ".response"))
        if response.exists():
            evidence.provenance(str(response.relative_to(evidence.root)))
    evidence.provenance(MARKETS + "/v1-report.md")
    return prices, buckets


def prepare_v1_reference(data_root, reference_root):
    """Rebuild this selected V1 evidence slice under the caller's capacity guard.

    Returns a manifest after atomically committing verified Zstd Parquet outputs.
    These are selected reference observations, never bulk acquisition progress or
    a claim that all observed accounts have complete starting state or equity.
    """
    data_root, reference_root = Path(data_root).resolve(), Path(reference_root).resolve()
    if data_root == reference_root or data_root in reference_root.parents and not (reference_root / AUDIT).is_dir():
        raise ValueError("Expected the frozen handoff nested under the dataset root")
    evidence = Evidence(reference_root, data_root)
    headers, receipts, response_checks = _source_material(evidence)
    events, event_index, episode_defs, summary = _events(evidence, headers)
    lifecycles, anchors, outcomes, membership = _episode_tables(evidence, event_index, episode_defs)
    actions, transfers, liquidations = _accounting_tables(evidence, event_index, membership, receipts)
    prices, funding = _early_prices(evidence)
    for row in events:
        row["audited_lifecycle_id"] = membership.get(row["source_entity_id"])
    normal = [row for row in lifecycles if not row["position_liquidated"]]
    if len({row["account"] for row in normal}) != 63 or {row["is_long"] for row in normal} != {True, False}:
        raise ValueError("Reference wallet/direction inventory disagrees with prior audit")
    receipt_rows = []
    for tx, (receipt, provenance) in sorted(receipts.items()):
        header = headers[receipt["blockHash"].lower()]
        if header["block_number"] != _int(receipt["blockNumber"]):
            raise ValueError("Receipt/header block identity mismatch")
        receipt_rows.append({"chain_id": 42161, "transaction_hash": tx,
                             "block_hash": receipt["blockHash"], "block_number": _int(receipt["blockNumber"]),
                             "transaction_index": _int(receipt["transactionIndex"]),
                             "receipt_success": True, "timestamp": header["timestamp"],
                             "gas_used_raw": str(_int(receipt["gasUsed"])),
                             "gas_cost_accounting_included": False, **provenance})
    validation = [{"check_name": name, "recorded_passing_assertions": count,
                   "this_run_reexecuted_original_check": False,
                   "interpretation": "retained-audit-check-count-not-independent-observations",
                   **evidence.provenance(AUDIT + "/audit-summary.json")}
                  for name, count in sorted(summary["checks"].items())]
    if sum(row["recorded_passing_assertions"] for row in validation) != 4861:
        raise ValueError("Recorded accounting assertion total mismatch")
    outputs = {
        "tables/reference_v1/vault_events.parquet": events,
        "tables/reference_v1/receipt_references.parquet": receipt_rows,
        "tables/reference_v1/block_headers.parquet": sorted(headers.values(), key=lambda row: row["block_number"]),
        "tables/reference_v1/collateral_transfer_observations.parquet": transfers,
        "tables/reference_v1/legacy_chainlink_observations.parquet": prices,
        "tables/reference_v1/daily_funding_buckets.parquet": funding,
        "derived/reference_v1/position_lifecycles.parquet": lifecycles,
        "derived/reference_v1/position_opening_anchors.parquet": anchors,
        "derived/reference_v1/accounting_actions.parquet": actions,
        "derived/reference_v1/liquidation_observations.parquet": liquidations,
        "derived/reference_v1/observed_outcomes.parquet": outcomes,
        "derived/reference_v1/recorded_audit_checks.parquet": validation,
    }
    counts = {"main_vault_logs": 6448, "additional_liquidation_opening_logs": 2,
              "unique_native_vault_logs": len(events),
              "header_timestamp_present_logs": sum(row["timestamp"] is not None for row in events),
              "header_timestamp_missing_logs": sum(row["timestamp"] is None for row in events),
              "main_complete_closing_episodes": len(normal), "main_complete_episode_accounts": 63,
              "complete_liquidation_episodes": 1, "liquidation_observations": len(liquidations),
              "liquidations_with_unresolved_opening": 10, "audited_lifecycles": len(lifecycles),
              "accounting_actions": len(actions), "receipt_references": len(receipt_rows),
              "collateral_transfer_observations": len(transfers), "early_chainlink_observations": len(prices),
              "early_price_prior_boundary_anchors": 2, "daily_funding_buckets": len(funding),
              "normal_long_episodes": sum(row["is_long"] for row in normal),
              "normal_short_episodes": sum(not row["is_long"] for row in normal)}
    manifest = {"schema_version": 1, "origin": ORIGIN, "status": "complete_selected_reference_preparation",
                "offline_rebuild": True, "network_requests": 0, "reference_root": str(reference_root),
                "whole_population_complete": False, "five_year_research_dataset_complete": False,
                "source_identity_not_changed_by_origin": True,
                "deduplication": "Native logs: chain_id,transaction_hash,log_index; legacy indexer: source entity and source entity ID. Derived accounting tables are views of those events, not additional money.",
                "counts": counts, "frozen_response_hashes_rechecked": response_checks,
                "original_accounting_assertions_recorded": 4861,
                "original_accounting_audit_executed_by_this_module": False,
                "checks_performed_this_run": ["78-response-ledger-SHA256-and-byte-counts", "contiguous-main-block-ranges",
                    "native-log-uniqueness-and-ABI-decoding", "matching-header-timestamps-only",
                    "opening-event-poststate-zero-size-anchor", "81-normal-USD-residuals-zero",
                    "episode-action-native-event-linkage", "receipt-collateral-transfer-exact-matches",
                    "early-Chainlink-8-decimal-values", "all-Parquet-value-roundtrips"],
                "eligibility": {"selected_position_accounting_supported": True,
                    "complete_defined_account_exposure": False, "reconciled_account_capital": False,
                    "continuous_market_risk_paths": False, "historical_rule_coverage": False,
                    "request_time_gate_candidates_constructed": False},
                "limitations": [
                    "The 81 ordinary episodes were selected by closing inside a short window; they are not representative traders.",
                    "ClosePosition emits pre-delete size; its emitted size is not remaining open exposure.",
                    "The liquidation's stored realisedPnl can be zero despite a marked loss and forfeited collateral; ordinary USD conservation is not asserted for it.",
                    "Fee10bps and some funding anchors are accounting inferences; historical parameter/runtime storage was unavailable.",
                    "Token transfers may pay routers/liquidators and are not a complete wallet capital or cash ledger; gas is not included.",
                    "Main events without retained exact matching headers keep null timestamps; RPC blockTimestamp=0 is not used as1970 data.",
                    "Legacy token-second price IDs can overwrite multiple updates; price inputs do not reconstruct final Vault bounds.",
                    "Daily funding endpoint timestamps are rounded and not exact historical availability; full price/rule/account coverage remains separate.",
                ],
                "sources": sorted(evidence.sources.values(), key=lambda row: row["path"]),
                "implementation_sha256": _hash(Path(__file__)),
                "adapter_sha256": _hash(Path(v1.__file__)), "files": {}}
    for relative, rows in outputs.items():
        manifest["files"][relative] = _parquet(data_root / relative, rows)
    manifest["parquet_bytes"] = sum(item["bytes"] for item in manifest["files"].values())
    # Source mutation must fail before the manifest claims a successful rebuild.
    for relative, source in evidence.sources.items():
        if _hash(reference_root / relative) != source["sha256"]:
            raise ValueError("Frozen source changed during offline preparation")
    _atomic_json(data_root / "manifests/reference-v1-preparation.json", manifest)
    return manifest
