"""Deterministic full-account recovery planning; no transport or persistent writes.

The caller supplies the complete affordable discovered address inventory, journals
its canonical accounts/native spellings, and enqueues these tasks. All rows retain
the original V2 source identity; an account expansion is not a second observation.
The parent V2 module owns schema validation, source fields and normalization.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
import re
from typing import Any

import gmx_local_v2 as v2

ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}\Z")
ACCOUNT_ENTITIES = ("positionChanges", "tradeActions")
MARKET_FILTER = {"positionChanges": "market", "tradeActions": "marketAddress"}


def _address(value: Any, label: str) -> str:
    if not isinstance(value, str) or not ADDRESS.fullmatch(value):
        raise ValueError(f"Invalid {label} address: {value!r}")
    return value


def account_inventory(accounts: Iterable[str | Mapping]) -> list[dict]:
    """Canonical identities plus every observed native source spelling.

    Accept raw account strings, source rows, or previously saved inventory rows.
    A normalized account_canonical alone cannot recover a lost source spelling:
    such input is accepted explicitly as that spelling, never checksum-invented.
    No cohort limit, profitability screen, minimum activity count or sampling is
    applied. Missing accounts in source rows are skipped and remain discovery gaps.
    """
    grouped = defaultdict(set)
    sources = {}
    for item in accounts:
        if isinstance(item, str):
            spellings = [item]
            expected = None
            source_id = None
        elif isinstance(item, Mapping):
            spellings = item.get("source_spellings") or item.get("native_spellings")
            if spellings is None:
                native = item.get("account", item.get("trader"))
                native = native if native is not None else item.get("account_canonical")
                if native is None:
                    continue
                spellings = [native]
            if isinstance(spellings, str):
                spellings = [spellings]
            expected = item.get("account_canonical")
            source_id = item.get("source_id", item.get("source_identity", item.get("discovery_source_id")))
        else:
            raise TypeError("Accounts must be address strings or row mappings")
        canonical_values = set()
        for native in spellings:
            native = _address(native, "account")
            canonical = native.lower()
            if expected is not None and canonical != _address(expected, "canonical account").lower():
                raise ValueError("Native account spelling disagrees with canonical identity")
            grouped[canonical].add(native)
            canonical_values.add(canonical)
            if source_id:
                value = str(source_id)
                sources[canonical] = min(sources.get(canonical, value), value)
        if len(canonical_values) > 1:
            raise ValueError("One inventory record cannot combine distinct accounts")
    return [{"account_canonical": canonical,
             "source_spellings": sorted(grouped[canonical]),
             "discovery_source_id": sources.get(canonical),
             "selection_rule": "all-eligible-discovered-addresses-no-sampling",
             "independent_person_count": None}
            for canonical in sorted(grouped)]


def account_batches(accounts: Iterable[str | Mapping], size: int = 100) -> list[dict]:
    """Stable for the same global inventory; no query has more than 100 spellings.

    Sort canonical identities, then native spellings. Case variants may require
    separate queries and can return overlapping source entities; global source-ID
    deduplication is mandatory. Persist the inventory before planning so a later
    discovery wave is identifiable, rather than silently changing old batches.
    """
    if not 1 <= size <= 100:
        raise ValueError("Account query batch size must be between 1 and 100")
    inventory = account_inventory(accounts)
    flattened = [(item["account_canonical"], native)
                 for item in inventory for native in item["source_spellings"]]
    result = []
    for offset in range(0, len(flattened), size):
        batch = flattened[offset:offset + size]
        native = [spelling for _, spelling in batch]
        canonical = sorted({account for account, _ in batch})
        result.append({"batch_id": "accounts:" + v2._digest(native),
                       "account_in": native, "canonical_accounts": canonical,
                       "canonical_account_count": len(canonical),
                       "source_spelling_count": len(native)})
    return result


def _exclusions(excluded_markets, entity: str) -> list[str]:
    if excluded_markets is None:
        return []
    values = excluded_markets.get(entity, []) if isinstance(excluded_markets, Mapping) else excluded_markets
    return sorted({_address(value, "excluded market") for value in values})


def account_tasks(config: dict, schema_dir, accounts,
                  excluded_markets=None) -> list[dict]:
    """Recover both complete V2 activity entities across every other market.

    account_in filtering preserves source case. Histories begin at the earliest
    retained indexed activity day, including pre-beta/pre-study records, and end
    at the frozen follow-up boundary. It is a source-observed inception boundary,
    not independent proof that no earlier deployment or indexer events existed.

    excluded_markets may be a list applied to both entities or an entity->list
    mapping. Only pass exclusions after *that entity's* full relevant interval has
    passed extraction checks. Empty/missing exclusions recover all markets. The
    caller must retain the completed excluded source rows and union/deduplicate
    them with these records. The function never presumes BTC/ETH is complete.
    """
    if config.get("chain_id", 42161) != 42161:
        raise ValueError("V2 cohorts are Arbitrum One only")
    study_start = v2._epoch(config["study_start_utc"])
    study_end = v2._epoch(config["study_end_exclusive_utc"])
    followup = v2._epoch(config["followup_end_exclusive_utc"])
    if not study_start < study_end <= followup:
        raise ValueError("Invalid fixed study/follow-up interval")
    source_start = v2._epoch(config.get("v2_indexed_activity_start_utc", v2.FIRST_ACTIVITY_DAY))
    # An override may extend prehistory, but must never quietly shorten it.
    if source_start > v2._epoch(v2.FIRST_ACTIVITY_DAY):
        raise ValueError("Account history start must include observed indexed inception")
    if source_start >= followup:
        raise ValueError("No V2 follow-up interval after indexed inception")
    schema_path = v2._resolve(schema_dir, "schema.json.gz", config.get("v2_schema_path"))
    types = v2._schema(str(schema_path))
    markets = v2.market_definitions(config, schema_dir)
    market_asset_map = {market["id"].lower(): market["asset"] for market in markets}
    batches = account_batches(accounts)
    task_list = []
    for batch in batches:
        for start, end in v2._periods(source_start, followup, monthly=True):
            # Split around study/follow-up boundaries so metadata is exact even
            # when a research window ends partway through a calendar month.
            bounds = sorted({start, end, *[v for v in (study_start, study_end) if start < v < end]})
            for lo, hi in zip(bounds, bounds[1:]):
                phase = "prehistory" if lo < study_start else "followup" if lo >= study_end else "study"
                for entity in ACCOUNT_ENTITIES:
                    typename = v2.SPECS[entity][0]
                    available = {field["name"] for field in types[typename + "WhereInput"]["inputFields"]}
                    if "account_in" not in available:
                        raise ValueError(f"Saved V2 schema lacks {entity}.account_in")
                    where = {"account_in": batch["account_in"]}
                    excluded = _exclusions(excluded_markets, entity)
                    excluded_filter = MARKET_FILTER[entity] + "_not_in"
                    exclusion_applied = bool(excluded and excluded_filter in available)
                    null_market_retained = False
                    if exclusion_applied:
                        field_info = next(field for field in types[typename]["fields"]
                                          if field["name"] == MARKET_FILTER[entity])
                        nullable = field_info["type"]["kind"] != "NON_NULL"
                        if nullable:
                            null_filter = MARKET_FILTER[entity] + "_isNull"
                            if "OR" in available and null_filter in available:
                                where["OR"] = [{excluded_filter: excluded}, {null_filter: True}]
                                null_market_retained = True
                            else:
                                # An exclusion that drops unresolved/null market
                                # records would corrupt account order recovery.
                                exclusion_applied = False
                        else:
                            where[excluded_filter] = excluded
                    context = {
                        "cohort_batch_id": batch["batch_id"],
                        "cohort_accounts": batch["canonical_accounts"],
                        "cohort_source_spellings": batch["account_in"],
                        "cohort_selection": "all-discovered-addresses-deterministic-batches-no-sampling",
                        "cohort_inventory_complete": False,
                        "cohort_inventory_status": "caller-must-report-global-discovery-progress",
                        "account_portfolio_scope": "all-relevant-v2-markets-including-other-asset-classes",
                        "cross_version_account_state_verified": False,
                        "source_activity_start_observed": v2.FIRST_ACTIVITY_DAY,
                        "market_asset_map": market_asset_map,
                        "token_asset_map": dict(v2.INDEX_ASSETS),
                        "study_start": study_start, "study_end": study_end, "followup_end": followup,
                        "excluded_previously_collected_markets": excluded if exclusion_applied else [],
                        "exclusion_precondition": "caller-certified-complete-same-entity-and-interval" if exclusion_applied else None,
                        "exclusion_filter_supported": excluded_filter in available,
                        "null_market_rows_explicitly_retained": null_market_retained,
                        "source_overlap_expected": not exclusion_applied or batch["source_spelling_count"] > batch["canonical_account_count"],
                        "global_dedup_key": "chain_id,protocol_version,source_entity,source_entity_id",
                        "completion_requires_union_with_excluded_rows": exclusion_applied,
                        "reconstruction_eligibility": "pending-ordering-state-and-accounting-validation",
                    }
                    task_list.append(v2._task(schema_path, entity, where, start=lo, end=hi,
                        scope="cohort_full_history_" + phase, priority=40, context=context))
    return sorted(task_list, key=lambda task: (task["start"], task["cohort_batch_id"], task["entity"]))


def source_identity(row: Mapping, entity: str | None = None) -> tuple[int, str, str, str]:
    """Identity shared by decision-market inventory and account expansion rows."""
    source_entity = entity or row.get("source_entity")
    source_id = row.get("source_entity_id", row.get("id"))
    if not isinstance(source_entity, str) or not isinstance(source_id, str):
        raise ValueError("Global source identity needs entity and original source ID")
    chain = row.get("chain_id", 42161)
    version = row.get("protocol_version", row.get("protocol", "v2"))
    if int(chain) != 42161 or version != "v2":
        raise ValueError("Expected an Arbitrum V2 source row")
    return int(chain), version, source_entity, source_id


def dedup_report(rows: Iterable[Mapping], entity: str | None = None,
                 previously_seen: Iterable[tuple] = ()) -> dict:
    """Compact correctness helper for a slice; use DuckDB for the full dataset.

    This counts source observations, not positions, executions, people or dollars.
    Raw page evidence remains immutable even when an analysis view removes overlap.
    """
    seen = set(previously_seen)
    accepted = total = duplicates = 0
    by_entity = defaultdict(lambda: {"fetched_rows": 0, "new_source_rows": 0, "duplicate_source_rows": 0})
    for row in rows:
        identity = source_identity(row, entity)
        name = identity[2]
        total += 1
        by_entity[name]["fetched_rows"] += 1
        if identity in seen:
            duplicates += 1
            by_entity[name]["duplicate_source_rows"] += 1
        else:
            seen.add(identity)
            accepted += 1
            by_entity[name]["new_source_rows"] += 1
    return {"fetched_rows": total, "new_unique_source_rows": accepted,
            "duplicate_source_rows": duplicates, "by_entity": dict(by_entity),
            "dedup_key": ["chain_id", "protocol_version", "source_entity", "source_entity_id"]}


def exposure_dependencies(rows: Iterable[Mapping], config: dict, schema_dir) -> dict:
    """Resolve market/token dependencies from observed cohort position changes.

    Pass account-recovery rows, not the entire market listing. Only markets with
    observed position changes are promoted; orders that never execute do not prove
    an exposure. Unknown mappings remain explicit and are never ticker-guessed.
    """
    mapping = v2.market_definitions(config, schema_dir)
    by_canonical = {market["id"].lower(): market for market in mapping}
    observed = defaultdict(set)
    collateral = set()
    for row in rows:
        entity = row.get("source_entity")
        if entity is not None and entity != "positionChanges":
            continue
        market = row.get("market", row.get("marketAddress", row.get("market_canonical")))
        if market is None:
            continue
        market = _address(market, "observed position market")
        observed[market.lower()].add(market)
        token = row.get("collateralToken", row.get("collateralTokenAddress"))
        if token:
            collateral.add(_address(token, "observed collateral token"))
    known = [by_canonical[key] for key in sorted(observed) if key in by_canonical]
    unresolved = [{"market_canonical": key, "observed_spellings": sorted(observed[key]),
                   "reason": "absent-from-retained-historical-market-mapping"}
                  for key in sorted(observed) if key not in by_canonical]
    tokens = sorted({market[field] for market in known
                     for field in ("indexToken", "longToken", "shortToken")} | collateral)
    return {"market_ids": [market["id"] for market in known],
            "market_definitions": known, "tokens": tokens,
            "unresolved_market_mappings": unresolved,
            "dependency_rule": "markets-present-in-recovered-position-events-plus-emitted-collateral",
            "market_listing_alone_establishes_exposure": False}


def dependency_tasks(config: dict, schema_dir, dependencies: Mapping,
                     already_collected_markets=(), already_collected_tokens=()) -> list[dict]:
    """Shared price/rate expansions; one task per missing identity/month.

    Prior collections may be excluded only if their source/time coverage is
    complete from the shared-history start through the same frozen follow-up.
    No account ID enters these tasks, so shared inputs are never stored per wallet.
    """
    schema_path = v2._resolve(schema_dir, "schema.json.gz", config.get("v2_schema_path"))
    start = v2._epoch(config.get("v2_shared_history_start_utc", v2.FIRST_MARKET_HISTORY_DAY))
    if start > v2._epoch(v2.FIRST_MARKET_HISTORY_DAY):
        raise ValueError("Dependency context must include observed shared-history inception")
    end = v2._epoch(config["followup_end_exclusive_utc"])
    if start >= end:
        raise ValueError("Invalid shared dependency history interval")
    old_markets = {_address(value, "previous market").lower() for value in already_collected_markets}
    old_tokens = {_address(value, "previous token").lower() for value in already_collected_tokens}
    markets = sorted({_address(value, "dependency market") for value in dependencies.get("market_ids", [])
                      if value.lower() not in old_markets})
    tokens = sorted({_address(value, "dependency token") for value in dependencies.get("tokens", [])
                     if value.lower() not in old_tokens})
    mapping = dependencies.get("market_definitions", [])
    context = {"market_asset_map": {market["id"].lower(): market.get("asset") for market in mapping},
               "token_asset_map": dict(v2.INDEX_ASSETS),
               "dependency_rule": dependencies.get("dependency_rule"),
               "shared_across_accounts": True,
               "global_dedup_key": "chain_id,protocol_version,source_entity,source_entity_id",
               "historical_publication_timestamp_known": False,
               "study_start": v2._epoch(config["study_start_utc"]),
               "study_end": v2._epoch(config["study_end_exclusive_utc"]), "followup_end": end}
    tasks = []
    for first, last in v2._periods(start, end, monthly=True):
        # One identity per task avoids changing filters and repeating previously
        # completed shared pages whenever another account discovers a new market.
        for token in tokens:
            tasks.append(v2._task(schema_path, "prices", {
                "token_in": [token], "type_eq": {"__enum__": "v2"}, "isSnapshot_eq": True},
                start=first, end=last, scope="cohort_shared_price_dependencies", priority=41,
                context={**context, "dependency_token": token,
                         "price_interpretation": "indexed-snapshot-not-native-oracle-event"}))
        for market in markets:
            for entity, field in (("fundingRateSnapshots", "marketAddress_in"),
                                   ("fundingBalanceOiSnapshots", "marketAddress_in"),
                                   ("borrowingRateSnapshots", "address_in")):
                where = {field: [market]}
                if entity == "borrowingRateSnapshots":
                    where["entityType_eq"] = {"__enum__": "Market"}
                tasks.append(v2._task(schema_path, entity, where,
                    start=first, end=last, scope="cohort_shared_market_dependencies", priority=41,
                    context={**context, "dependency_market": market,
                             "account_charge_interpretation": "indexed-snapshots-not-actual-charges"}))
    return sorted(tasks, key=lambda task: (task["start"], task["entity"], task["id"]))


def timestamp_recovery_notes() -> dict:
    """Efficient V1 timestamp recovery without unsupported interpolation."""
    return {
        "deduplicate_first": "Collect distinct (chain_id, block_hash, block_number); many Vault logs share one block. Fetch at most one header per missing block hash, not one receipt/header per event.",
        "reuse_exact_evidence": "Reuse retained RPC headers and receipt-linked header evidence. Legacy chainlinkPrices/fastPrices period:any contain exact event blockNumber/timestamp pairs; those can supply source-qualified indexed timestamps for matching blocks, with indexer-only provenance until a header corroborates the block hash.",
        "do_not_confuse_bucket_time": "Funding daily bucket timestamp/startTimestamp/endTimestamp are rounded and cannot anchor a block's exact timestamp. Price daily/hourly snapshot labels also cannot substitute for event time.",
        "provider_efficiency": "Use bounded JSON-RPC batches of missing distinct headers under the shared per-service HTTP pacing, response cap and logical-method counters. No default receipt per log is needed.",
        "prioritize": "Resolve account position-event blocks and ambiguous ordering first; shared pool context can retain ordered block keys with timestamp unavailable until required. Month endpoint binary searches bound extraction but do not date interior events.",
        "do_not_interpolate": "Do not interpolate arbitrary block timestamps or label every event with its chunk boundary. Missing exact timestamps remain explicit.",
        "alternative_indexer": "A complete public V1 raw event endpoint is still unverified; no archive timestamp API is assumed available. Investigate a specific indexed block source only when measured unique-header workload warrants it.",
    }
