"""Discover all observed BTC/ETH accounts and journal deterministic recovery tasks.

Only committed acquisition pages and verified reference-preparation outputs are
read. No network calls occur. The caller holds Store.lock(); Store methods enforce
capacity and atomic commits. A partial source snapshot remains explicitly partial.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from types import SimpleNamespace
import json
from pathlib import Path

import gmx_local_cohort as cohort
import gmx_local_oracles as oracles
import gmx_local_v1 as v1
import gmx_local_v2 as v2
from gmx_local_store import canonical, digest, parquet_bytes, read_json, read_journal, utcnow

STATE_PATH = "checkpoints/cohort-expansion.json"
ACCOUNTING_PLANNER_VERSION = 1
REFERENCE_INPUTS = {
    "manifests/reference-preparation.json": {
        "tables/reference_evidence/position_events.parquet": ("v2", "positionChanges"),
        "tables/reference_evidence/orders.parquet": ("v2", "tradeActions"),
    },
    "manifests/reference-v1-preparation.json": {
        "tables/reference_v1/vault_events.parquet": ("v1", "vaultLogs"),
    },
}
COLUMNS = ["account", "trader", "account_canonical", "source_id", "id", "source_entity_id",
           "market", "marketAddress", "market_canonical", "indexToken", "index_token",
           "collateralToken", "collateralTokenAddress", "collateral_token", "event_name",
           "timestamp", "source_timestamp_seconds", "blockNumber", "source_entity"]


def _file_hash(path):
    import hashlib
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _safe_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Discovery input escapes data root: " + str(relative))
    return path


def _coalesce(row, *fields):
    return next((row[field] for field in fields if row.get(field) is not None), None)


def _addresses(values):
    return {value for value in values if isinstance(value, str) and cohort.ADDRESS.fullmatch(value)}


def _covers(intervals, start, end):
    cursor = start
    for lo, hi in sorted(intervals):
        if hi <= cursor:
            continue
        if lo > cursor:
            return False
        cursor = max(cursor, hi)
        if cursor >= end:
            return True
    return cursor >= end


def _snapshot_inputs(store, tasks):
    """Checkpoint pages, not broad file globs, decide which Parquet is committed."""
    root = Path(store.root)
    file_journal = read_journal(root / "manifests/files.jsonl")
    published = {row["path"]: row for row in file_journal if row.get("path")}
    inputs, statuses, gaps = {}, {}, []
    for task in tasks:
        checkpoint = store.checkpoint(task)
        statuses[task["id"]] = checkpoint
        if task.get("entity") not in ("positionChanges", "tradeActions", "vaultLogs"):
            continue
        for page in checkpoint.get("pages", []):
            relative = page.get("parquet_ref")
            if not relative:
                if page.get("rows", 0):
                    raise ValueError("Committed nonempty page lacks a Parquet reference")
                continue
            expected = page.get("parquet_sha256") or published.get(relative, {}).get("sha256")
            if not expected:
                raise ValueError("Committed Parquet lacks a checksum: " + relative)
            path = _safe_path(root, relative)
            if not path.is_file() or _file_hash(path) != expected:
                raise ValueError("Committed discovery page failed checksum: " + relative)
            entry = {"path": relative, "sha256": expected, "bytes": path.stat().st_size,
                     "rows": page["rows"], "protocol": task["protocol"], "entity": task["entity"],
                     "origin": "committed-acquisition", "task_id": task["id"],
                     "scope": task.get("scope"), "task_status": checkpoint.get("status")}
            if relative in inputs and any(inputs[relative][field] != entry[field] for field in ("sha256", "rows", "protocol", "entity")):
                raise ValueError("Conflicting metadata for one committed page")
            inputs[relative] = entry
    for manifest_relative, files in REFERENCE_INPUTS.items():
        manifest_path = root / manifest_relative
        if not manifest_path.exists():
            gaps.append({"code": "reference-preparation-not-present", "manifest": manifest_relative})
            continue
        manifest = read_json(manifest_path)
        if not str(manifest.get("status", "")).startswith("complete_selected_reference"):
            gaps.append({"code": "reference-preparation-not-complete", "manifest": manifest_relative})
            continue
        for relative, (protocol, entity) in files.items():
            metadata = manifest.get("files", {}).get(relative)
            if not metadata:
                raise ValueError("Complete reference manifest lacks required table: " + relative)
            path = _safe_path(root, relative)
            if not path.is_file() or _file_hash(path) != metadata["sha256"]:
                raise ValueError("Reference discovery table failed checksum: " + relative)
            inputs[relative] = {"path": relative, "sha256": metadata["sha256"],
                "rows": metadata["rows"], "bytes": path.stat().st_size,
                "protocol": protocol, "entity": entity, "origin": "selected-reference",
                "reference_manifest": manifest_relative, "reference_manifest_sha256": _file_hash(manifest_path)}
    return sorted(inputs.values(), key=lambda row: row["path"]), statuses, gaps


def _rows(root, item):
    import pyarrow.parquet as pq
    parquet = pq.ParquetFile(root / item["path"])
    if parquet.metadata.num_rows != item["rows"]:
        raise ValueError("Committed Parquet row count mismatch: " + item["path"])
    columns = [name for name in COLUMNS if name in parquet.schema_arrow.names]
    for batch in parquet.iter_batches(batch_size=8192, columns=columns):
        yield from batch.to_pylist()


def _checksum_function(store):
    """Use the retained RPC-tested, standard-library Keccak implementation."""
    reference = store.config.get("reference_root")
    if not reference:
        return None, {"code": "checksum-query-spelling-unavailable", "reason": "reference-root-not-configured"}
    path = Path(reference).resolve() / ".local/gmx-recovery/rules-charges/keccak.py"
    if not path.is_relative_to(Path(store.root).resolve()) or not path.is_file():
        return None, {"code": "checksum-query-spelling-unavailable", "reason": "retained-keccak-helper-not-present"}
    namespace = {"__name__": "gmx_expansion_retained_keccak"}
    # Avoid SourceFileLoader cache writes in the frozen reference directory.
    exec(compile(path.read_text(), str(path), "exec"), namespace)
    module = SimpleNamespace(**namespace)
    if module.hexhash(b"") != "0xc5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470":
        raise ValueError("Retained Keccak helper failed its known vector")
    signature = "IncreasePosition(bytes32,address,address,address,uint256,uint256,bool,uint256,uint256)"
    if module.hexhash(signature.encode()) != "0x2fe68525253654c21998f35787a8d0f361905ef647c854092430ab65f2f15022":
        raise ValueError("Retained Keccak helper disagrees with RPC-confirmed event selector")
    def checksum(address):
        lower = address[2:].lower()
        hashed = module.digest(lower.encode()).hex()
        return "0x" + "".join(letter.upper() if letter in "abcdef" and int(hashed[i], 16) >= 8 else letter
                               for i, letter in enumerate(lower))
    return checksum, {"path": str(path.relative_to(store.root)), "sha256": _file_hash(path),
                      "role": "derived-EIP55-query-spelling-only; not-an-observed-source-field"}


def _discover(store, inputs, mapping):
    market_map = {market["id"].lower(): market for market in mapping}
    accounts = {}
    exposures = defaultdict(dict)
    v1_exposures = defaultdict(dict)
    scanned = Counter()
    missing_identity = Counter()
    for item in inputs:
        for row in _rows(Path(store.root), item):
            scanned[item["protocol"] + ":" + item["entity"]] += 1
            account = _coalesce(row, "account", "trader", "account_canonical")
            if account is None:
                missing_identity[item["protocol"] + ":" + item["entity"]] += 1
                continue
            if not isinstance(account, str) or not cohort.ADDRESS.fullmatch(account):
                raise ValueError("Malformed account in committed source page")
            account_key = account.lower()
            asset = None
            market = _coalesce(row, "market", "marketAddress", "market_canonical")
            if item["protocol"] == "v2":
                if market:
                    if not isinstance(market, str) or not cohort.ADDRESS.fullmatch(market):
                        raise ValueError("Malformed source market address")
                    asset = market_map.get(market.lower(), {}).get("asset")
                if item["entity"] == "positionChanges" and market:
                    dependency = exposures[account_key].setdefault(market.lower(), {"spellings": set(), "collateral": set()})
                    dependency["spellings"].add(market)
                    token = _coalesce(row, "collateralToken", "collateralTokenAddress", "collateral_token")
                    if token:
                        if not cohort.ADDRESS.fullmatch(token):
                            raise ValueError("Malformed emitted collateral address")
                        dependency["collateral"].add(token)
            elif item["protocol"] == "v1":
                token = _coalesce(row, "indexToken", "index_token")
                if token:
                    if not isinstance(token, str) or not cohort.ADDRESS.fullmatch(token):
                        raise ValueError("Malformed emitted V1 index token")
                    asset = next((asset for asset, native in v1.TOKENS.items() if native == token.lower()), None)
                    dependency = v1_exposures[account_key].setdefault(token.lower(), set())
                    collateral = _coalesce(row, "collateralToken", "collateral_token")
                    if collateral:
                        if not isinstance(collateral, str) or not cohort.ADDRESS.fullmatch(collateral):
                            raise ValueError("Malformed emitted V1 collateral token")
                        dependency.add(collateral.lower())
            if asset not in store.config.get("decision_assets", ["BTC", "ETH"]):
                continue
            entry = accounts.setdefault(account_key, {"source_spellings": set(), "protocols": set(),
                "assets": set(), "origins": set(), "first_timestamp": None, "last_timestamp": None,
                "undated_activity_seen": False, "discovery_source_id": None})
            entry["source_spellings"].add(account)
            entry["protocols"].add(item["protocol"])
            entry["assets"].add(asset)
            entry["origins"].add(item["origin"])
            timestamp = _coalesce(row, "timestamp", "source_timestamp_seconds")
            if isinstance(timestamp, int) and not isinstance(timestamp, bool):
                entry["first_timestamp"] = min(entry["first_timestamp"], timestamp) if entry["first_timestamp"] is not None else timestamp
                entry["last_timestamp"] = max(entry["last_timestamp"], timestamp) if entry["last_timestamp"] is not None else timestamp
            else:
                entry["undated_activity_seen"] = True
            source = row.get("source_id") or f"{item['protocol']}:{item['entity']}:{row.get('source_entity_id',row.get('id'))}"
            entry["discovery_source_id"] = min(entry["discovery_source_id"], source) if entry["discovery_source_id"] else source
    # A source spelling may first occur on a non-BTC/ETH exposure for an account
    # discovered later in the same snapshot. Read only relevant account columns a
    # second time; preserve every observed variant for the full source account.
    for item in inputs:
        if item["protocol"] != "v2":
            continue
        for row in _rows(Path(store.root), item):
            account = _coalesce(row, "account", "trader", "account_canonical")
            if isinstance(account, str) and account.lower() in accounts:
                accounts[account.lower()]["source_spellings"].add(account)
    inventory = []
    for account, value in sorted(accounts.items()):
        inventory.append({"account_canonical": account, "source_spellings": sorted(value["source_spellings"]),
            "observed_decision_protocols": sorted(value["protocols"]), "decision_assets_seen": sorted(value["assets"]),
            "discovery_origins": sorted(value["origins"]), "first_observed_timestamp": value["first_timestamp"],
            "last_observed_timestamp": value["last_timestamp"], "undated_activity_seen": value["undated_activity_seen"],
            "discovery_source_id": value["discovery_source_id"],
            "selection_rule": "every-observed-BTC-or-ETH-position-related-account; no-PnL-or-winner-filter",
            "eligible_training_account": None, "independent_person_identity": None})
    dependency_rows = []
    for account in sorted(accounts):
        for key, value in sorted(exposures.get(account, {}).items()):
            dependency_rows.append({"account_canonical": account, "market": sorted(value["spellings"])[0],
                                    "protocol": "v2", "source_entity": "positionChanges",
                                    "collateral_tokens": sorted(value["collateral"])})
        for token, collateral in sorted(v1_exposures.get(account, {}).items()):
            dependency_rows.append({"account_canonical": account, "index_token": token,
                                    "protocol": "v1", "source_entity": "vaultLogs",
                                    "collateral_tokens": sorted(collateral)})
    return inventory, dependency_rows, dict(scanned), dict(missing_identity)


def _coverage(store, tasks, statuses, mapping):
    config = store.config
    study_start = v2._epoch(config["study_start_utc"])
    followup = v2._epoch(config["followup_end_exclusive_utc"])
    rows = []
    for asset in config.get("decision_assets", ["BTC", "ETH"]):
        expected = {market["id"].lower() for market in mapping if market["asset"] == asset}
        for entity, field in cohort.MARKET_FILTER.items():
            matching = [task for task in tasks if task.get("protocol") == "v2" and task.get("entity") == entity
                and str(task.get("scope", "")).startswith("decision_market_")
                and task.get("asset") == asset
                and task.get("time_field") == "timestamp"
                and set(task.get("where", {})) == {field + "_in", "timestamp_gte", "timestamp_lt"}
                and task["where"]["timestamp_gte"] == task.get("start")
                and task["where"]["timestamp_lt"] == task.get("end")
                and {value.lower() for value in task.get("where", {}).get(field + "_in", [])} == expected]
            complete = [task for task in matching if statuses.get(task["id"], {}).get("status") == "complete"
                        and statuses.get(task["id"], {}).get("complete_indexed_extraction") is True]
            start = max(study_start, v2._epoch(v2.FIRST_ACTIVITY_DAY))
            rows.append({"protocol": "v2", "asset": asset, "entity": entity,
                "planned_tasks": len(matching), "complete_tasks": len(complete),
                "requested_start": start, "requested_end": followup,
                "complete_declared_query_intervals": _covers([(task["start"], task["end"]) for task in complete], start, followup)})
    matching = [task for task in tasks if task.get("protocol") == "v1" and task.get("dialect") == "rpc_logs"
                and task.get("address", "").lower() == v1.VAULT and not task.get("topics")]
    complete = [task for task in matching if statuses.get(task["id"], {}).get("status") == "complete"
                and statuses.get(task["id"], {}).get("complete_log_range_extraction") is True]
    rows.append({"protocol": "v1", "asset": "BTC/ETH-plus-Vault-state-context", "entity": "vaultLogs",
        "planned_tasks": len(matching), "complete_tasks": len(complete), "requested_start": 0,
        "requested_end": followup, "complete_declared_query_intervals": _covers(
            [(task["start"], task["end"]) for task in complete], 0, followup)})
    return rows


def _covering_scheduled(candidate, tasks):
    """Reuse pending shared requests without describing them as collected."""
    wanted = {key: value for key, value in candidate["where"].items()
              if key not in (candidate["time_field"] + "_gte", candidate["time_field"] + "_lt")}
    matching = []
    for task in tasks:
        if task.get("protocol") != candidate["protocol"] or task.get("entity") != candidate["entity"] or task.get("start") is None:
            continue
        if any(task.get(key) != candidate.get(key) for key in ("url", "dialect", "root_field", "time_field")):
            continue
        if not set(candidate.get("fields", [])) <= set(task.get("fields", [])):
            continue
        filters = {key: value for key, value in task["where"].items()
                   if key not in (task["time_field"] + "_gte", task["time_field"] + "_lt")}
        if set(filters) != set(wanted):
            continue
        if not all(set(value) <= set(filters[key]) if key.endswith("_in") and isinstance(value, list)
                   else value == filters[key] for key, value in wanted.items()):
            continue
        if task["start"] < candidate["end"] and task["end"] > candidate["start"]:
            matching.append(task)
    if _covers([(task["start"], task["end"]) for task in matching], candidate["start"], candidate["end"]):
        return sorted(task["id"] for task in matching)
    return []


def _assigned_batches(state, tasks, current_spellings):
    """Preserve assignments even if a crash interrupts a discovery wave."""
    batches = {row["batch_id"]: dict(row) for row in state.get("account_batches", [])}
    prior_planned = set(state.get("planned_query_spellings", []))
    validated_sources = {}
    # Upgrade the initial checkpoint form without regrouping its journalled
    # batches. The original query list is the authority for batch membership.
    for task in tasks:
        if not task.get("cohort_batch_id"):
            continue
        native = task.get("cohort_source_spellings") or task.get("where", {}).get("account_in")
        cached = validated_sources.get(task["cohort_batch_id"])
        if cached is not None and native == cached[0]:
            batch = dict(cached[1])
        else:
            candidate = cohort.account_batches(native)
            if len(candidate) != 1 or candidate[0]["batch_id"] != task["cohort_batch_id"]:
                raise ValueError("Journalled cohort batch identity is inconsistent")
            batch = candidate[0]
            # Monthly/entity tasks repeat the same exact source list. Reuse only
            # after validating that list and its batch ID; changed spellings
            # still follow the full validation path above.
            validated_sources[task["cohort_batch_id"]] = (list(native), dict(batch))
        batch["journal_status"] = "complete" if set(native) <= prior_planned else "pending"
        old = batches.setdefault(batch["batch_id"], batch)
        if old["account_in"] != batch["account_in"]:
            raise ValueError("A cohort batch ID has conflicting source spellings")
    assigned = set()
    for batch in batches.values():
        candidate = cohort.account_batches(batch["account_in"])
        if len(candidate) != 1 or candidate[0]["batch_id"] != batch["batch_id"]:
            raise ValueError("Saved cohort batch identity is inconsistent")
        if assigned.intersection(batch["account_in"]):
            raise ValueError("One source spelling was assigned to multiple batches")
        assigned.update(batch["account_in"])
    if prior_planned - assigned:
        raise ValueError("Planned spellings lack their original persisted task batches")
    new_spellings = sorted(current_spellings - assigned)
    for batch in cohort.account_batches(new_spellings):
        batches[batch["batch_id"]] = {**batch, "journal_status": "pending"}
    return sorted(batches.values(), key=lambda row: row["batch_id"]), new_spellings


def _uncovered(intervals, start, end):
    """Exact half-open gaps; adjacent scheduled intervals cover continuously."""
    gaps, cursor = [], start
    for lo, hi in sorted(intervals):
        if hi <= cursor or lo >= end:
            continue
        if lo > cursor:
            gaps.append((cursor, min(lo, end)))
        cursor = max(cursor, min(hi, end))
        if cursor >= end:
            break
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def _accounting_plans(config, state, batches, market_ids, tasks):
    """Plan additions separately from the original account-history completion.

    Returned completion markers are proposals: expand persists them only after
    all corresponding tasks have been durably appended. Native market coverage
    uses exact event/address filters, never the GraphQL-only reuse helper.
    """
    if not config.get('additional_accounting_collection', False):
        return [], [], None, {'enabled': False}
    import gmx_local_v2_accounting as accounting
    current = state.get('accounting_planner_version') == ACCOUNTING_PLANNER_VERSION
    old_batches = set(state.get('accounting_planned_batch_ids', [])) if current else set()
    old_markets = set(state.get('accounting_planned_market_ids', [])) if current else set()
    todo = [batch for batch in batches if batch['batch_id'] not in old_batches]
    account_tasks = []
    for batch in todo:
        account_tasks.extend(accounting.account_tasks(config, batch['account_in']))
    wanted = {market.lower(): market for market in market_ids}
    intervals = defaultdict(list)
    expected_names = {accounting.hexhash(name.encode()) for name in accounting.MARKET_EVENTS}
    expected_signatures = set(accounting.ABI_SIGNATURES)
    for task in tasks:
        if task.get('source_module') != accounting.MODULE or task.get('entity') != 'marketAccountingUpdates':
            continue
        topics = task.get('topics') or []
        if (task.get('dialect') != 'rpc_logs' or task.get('url') != accounting.RPC_URL
                or task.get('address', '').lower() != accounting.EMITTER
                or len(topics) != 3 or any(not isinstance(value, list) for value in topics)
                or set(topics[0]) != expected_signatures or set(topics[1]) != expected_names
                or task.get('from_block') is not None or task.get('to_block_exclusive') is not None
                or not isinstance(task.get('start'), int) or not isinstance(task.get('end'), int)):
            continue
        for topic in topics[2]:
            # Require an exact zero-padded address, not any bytes32 suffix.
            if not isinstance(topic, str) or len(topic) != 66 or topic[:26].lower() != '0x' + '0' * 24:
                continue
            market = '0x' + topic[-40:].lower()
            if market in wanted:
                intervals[market].append((task['start'], task['end']))
    start = v2._epoch(accounting.START)
    end = v2._epoch(config['followup_end_exclusive_utc'])
    covered = {market for market, spans in intervals.items() if _covers(spans, start, end)}
    new_markets = [wanted[key] for key in sorted(set(wanted) - old_markets - covered)]
    market_tasks = accounting.market_tasks(config, new_markets) if new_markets else []
    markers = {'accounting_planner_version': ACCOUNTING_PLANNER_VERSION,
               'accounting_planned_batch_ids': sorted(old_batches | {batch['batch_id'] for batch in batches}),
               'accounting_planned_market_ids': sorted(old_markets | set(wanted))}
    return account_tasks, market_tasks, markers, {
        'enabled': True, 'planner_version': ACCOUNTING_PLANNER_VERSION,
        'account_batches_needing_planning': [batch['batch_id'] for batch in todo],
        'account_tasks_proposed': len(account_tasks), 'market_tasks_proposed': len(market_tasks),
        'market_ids_already_covered_by_exact_native_filters': sorted(covered),
        'market_ids_newly_planned': sorted(m.lower() for m in new_markets),
        'scheduled_coverage_is_not_extraction': True}


def oracle_dependency_tasks(config, tasks, tokens):
    """Plan only unscheduled native token/time coverage at the known emitter.

    Scheduling is not collection. Existing pending/deferred tasks remain their
    original queries; expansion never changes them or marks them complete.
    Actual topic filters, source contract and UTC bounds determine reuse.
    """
    required = sorted({oracles._address(token) for token in tokens})
    start = oracles._epoch('2023-07-01T00:00:00Z')
    end = oracles._epoch(config['followup_end_exclusive_utc'])
    scheduled = defaultdict(list)
    source_tasks = defaultdict(set)
    for task in tasks:
        if any(task.get(key) != value for key, value in {
            'protocol': 'v2', 'dialect': 'rpc_logs', 'entity': 'oraclePriceUpdates',
            'url': oracles.RPC_URL, 'time_field': 'timestamp'}.items()):
            continue
        if str(task.get('address', '')).lower() != oracles.EMITTER or task.get('from_block') is not None:
            continue
        topics = task.get('topics')
        if not isinstance(topics, list) or len(topics) != 3 or topics[0] is not None or topics[1] != oracles.ORACLE_NAME_HASH:
            continue
        lo, hi = task.get('start'), task.get('end')
        if any(not isinstance(value, int) or isinstance(value, bool) for value in (lo, hi)) or not lo < hi:
            continue
        native = topics[2] if isinstance(topics[2], list) else [topics[2]]
        for topic in native:
            if not isinstance(topic, str) or len(topic) != 66 or topic[:26].lower() != '0x' + '0' * 24:
                continue
            try:
                token = oracles._address('0x' + topic[-40:])
            except ValueError:
                continue
            if token in required:
                scheduled[token].append((lo, hi))
                source_tasks[token].add(task['id'])
    fresh, gaps, unknown = [], [], set()
    for token in required:
        missing = _uncovered(scheduled[token], start, end)
        for lo, hi in missing:
            gaps.append({'token': token, 'start': lo, 'end': hi})
        if not missing:
            continue
        # Exact single-token queries keep task IDs stable as the cohort grows.
        for candidate in oracles.initial_tasks(config, token_addresses_only=[token]):
            for lo, hi in missing:
                first, last = max(lo, candidate['start']), min(hi, candidate['end'])
                if first >= last:
                    continue
                task = {**candidate, 'start': first, 'end': last,
                        'id': candidate['id'].rsplit(':', 2)[0] + f':{first}:{last}',
                        'shared_across_accounts': True, 'dependency_token': token,
                        'dependency_rule': 'tokens-in-observed-cohort-position-market-and-collateral-dependencies',
                        'scheduled_coverage_is_not_extraction': True}
                fresh.append(task)
                if task['tokens'][token].get('token_decimals') is None:
                    unknown.add(token)
    return sorted(fresh, key=lambda task: (task['priority'], task['start'], task['id'])), {
        'requested_tokens': required, 'requested_start': start, 'requested_end': end,
        'previously_scheduled_task_ids_by_token': {token: sorted(source_tasks[token]) for token in required},
        'uncovered_token_intervals_before_expansion': gaps,
        'new_task_count': len(fresh), 'new_tokens_with_unknown_price_scale': sorted(unknown),
        'scheduled_coverage_is_not_extraction': True,
        'historical_contract_inventory_complete': False,
        'rule': 'exact-native-token-filter-and-contiguous-UTC-coverage-at-evidenced-candidate-emitter'}


def expand(store, tasks):
    """Journal every new observed account spelling and its observed dependencies.

    Safe to repeat after a crash: existing task IDs are read from the journal,
    and planned spellings are checkpointed only after every task append succeeds.
    No full-population or complete-account-state claim follows from discovery.
    """
    root = Path(store.root).resolve()
    schema_dir = root / "manifests/schemas/v2-preflight"
    existing = {task["id"]: task for task in tasks}
    for task in read_journal(root / "manifests/related-tasks.jsonl", store):
        existing.setdefault(task["id"], task)
    tasks = list(existing.values())
    mapping = v2.market_definitions(store.config, schema_dir)
    inputs, statuses, gaps = _snapshot_inputs(store, tasks)
    inventory, exposure_rows, scanned, missing = _discover(store, inputs, mapping)
    checksum, checksum_evidence = _checksum_function(store)
    if checksum is None:
        gaps.append(checksum_evidence)
    for account in inventory:
        derived = checksum(account["account_canonical"]) if checksum else None
        account["derived_eip55_query_spelling"] = derived if derived not in account["source_spellings"] else None
        account["query_spellings"] = sorted(set(account["source_spellings"]) | ({derived} if derived else set()))
    state = read_json(root / STATE_PATH, {})
    prior_planned = set(state.get("planned_query_spellings", []))
    current_spellings = {value for account in inventory for value in account["query_spellings"]}
    frozen_scope = {key: store.config.get(key) for key in
                    ("chain_id", "study_start_utc", "study_end_exclusive_utc", "followup_end_exclusive_utc")}
    frozen_scope["v2_indexed_activity_start_utc"] = store.config.get("v2_indexed_activity_start_utc", v2.FIRST_ACTIVITY_DAY)
    if state.get("frozen_query_scope") not in (None, frozen_scope):
        raise ValueError("Cohort query interval changed; explicitly migrate existing batch plans")
    batches, new_spellings = _assigned_batches(state, tasks, current_spellings)
    # No excluded markets: the current snapshot is partial and entity-level
    # interval completeness must not be inferred from a successful sample chunk.
    fresh_accounts = []
    for batch in batches:
        if batch["journal_status"] != "complete":
            fresh_accounts.extend(cohort.account_tasks(store.config, schema_dir, batch["account_in"], excluded_markets=None))
    for task in fresh_accounts:
        task["query_spelling_interpretation"] = "observed-native-spellings-plus-explicit-derived-EIP55-variants"
        task["cohort_inventory_complete"] = False
    flattened = []
    v1_tokens = set()
    for row in exposure_rows:
        if row["protocol"] == "v1":
            v1_tokens.update([row["index_token"], *row["collateral_tokens"]])
            continue
        for token in row["collateral_tokens"] or [None]:
            flattened.append({"source_entity": "positionChanges", "market": row["market"], "collateralToken": token})
    dependencies = cohort.exposure_dependencies(flattened, store.config, schema_dir)
    shared_candidates = cohort.dependency_tasks(store.config, schema_dir, dependencies)
    known_v1_assets = {token: asset for asset, token in v1.TOKENS.items()}
    for task in v1.graph_tasks(store.config, {known_v1_assets.get(token, "token:" + token): token for token in sorted(v1_tokens)}):
        task.update(scope="cohort_shared_v1_token_dependencies_" + task["scope"], priority=41,
                    shared_across_accounts=True, dependency_token=task["where"]["token"],
                    dependency_rule="emitted-index-and-collateral-tokens-in-observed-account-Vault-position-events",
                    global_dedup_key="chain_id,protocol_version,source_entity,source_entity_id")
        shared_candidates.append(task)
    fresh_shared, reused_shared = [], {}
    shared_entities = {task["entity"] for task in shared_candidates}
    scheduled_by_entity = defaultdict(list)
    for task in tasks:
        if task.get("entity") in shared_entities:
            scheduled_by_entity[task["entity"]].append(task)
    for candidate in shared_candidates:
        covering = _covering_scheduled(candidate, scheduled_by_entity[candidate["entity"]])
        if covering:
            reused_shared[candidate["id"]] = covering
        else:
            fresh_shared.append(candidate)
    native_oracle_tasks, native_oracle_expansion = oracle_dependency_tasks(store.config, tasks, dependencies['tokens'])
    fresh_shared.extend(native_oracle_tasks)
    accounting_accounts, accounting_markets, accounting_markers, accounting_plan = _accounting_plans(
        store.config, state, batches, dependencies['market_ids'], tasks)
    # Native tasks have no GraphQL `where`/time-field filters and must not pass
    # through _covering_scheduled. Exact native reuse occurs in the planner.
    fresh_accounts.extend(accounting_accounts)
    fresh_shared.extend(accounting_markets)
    accounting_task_ids = {task['id'] for task in accounting_accounts + accounting_markets}
    all_fresh = fresh_accounts + fresh_shared
    # Detect genuine ID/query collisions, while keeping the original task's
    # immutable context when the same source query is rediscovered later.
    for task in all_fresh:
        old = existing.get(task["id"])
        if old and any(old.get(key) != task.get(key) for key in ("url", "entity", "where", "fields", "dialect",
                                                               "address", "topics", "start", "end", "source_module")):
            raise ValueError("A discovered task ID collides with another query")
    fresh_by_id = {task["id"]: task for task in all_fresh}
    queued = [task for identifier, task in fresh_by_id.items() if identifier not in existing]
    account_task_ids = {task["id"] for task in fresh_accounts}
    shared_task_ids = {task["id"] for task in fresh_shared}
    snapshot_id = digest(canonical({"inputs": inputs, "accounts": inventory, "exposures": exposure_rows,
                                   "followup": store.config["followup_end_exclusive_utc"]}).encode())[:24]
    accounts_ref = f"tables/discovery/accounts-{snapshot_id}.parquet"
    exposures_ref = f"tables/discovery/account-markets-{snapshot_id}.parquet"
    accounts_body = parquet_bytes(inventory)
    exposures_body = parquet_bytes(exposure_rows)
    store.write_bytes(accounts_ref, accounts_body, immutable=True)
    store.write_bytes(exposures_ref, exposures_body, immutable=True)
    coverage = _coverage(store, tasks, statuses, mapping)
    manifest = {"schema_version": 1, "snapshot_id": snapshot_id, "updated_at_utc": utcnow(),
        "status": "partial-observed-account-inventory", "network_requests": 0,
        "complete_eligible_account_population": False, "account_state_reconstructed": False,
        "all_planned_decision_inventory_intervals_complete": all(row["complete_declared_query_intervals"] for row in coverage),
        "selection_rule": "every-observed-BTC/ETH-account; both-directions-and-all-outcomes; no-PnL-or-activity-count-screen",
        "canonical_accounts": len(inventory), "source_observed_address_spellings": sum(len(row["source_spellings"]) for row in inventory),
        "derived_EIP55_query_spellings": sum(row["derived_eip55_query_spelling"] is not None for row in inventory),
        "new_query_spellings": len(new_spellings), "accounts_from_v1_observations": sum("v1" in row["observed_decision_protocols"] for row in inventory),
        "persisted_account_batches": len(batches), "batch_assignment_policy": "immutable-existing-batches; only-new-spellings-assigned",
        "accounts_from_v2_observations": sum("v2" in row["observed_decision_protocols"] for row in inventory),
        "accounts_with_undated_observations": sum(row["undated_activity_seen"] for row in inventory),
        "scanned_rows_including_source_overlap": scanned, "rows_without_source_account": missing,
        "counts_are_not_independent_people_or_unique_trade_counts": True,
        "global_source_deduplication_required": "chain_id,protocol_version,source_entity,source_entity_id",
        "main_market_exclusions_applied": [], "account_tasks_newly_journalled": sum(task["id"] in account_task_ids for task in queued),
        "shared_tasks_newly_journalled": sum(task["id"] in shared_task_ids for task in queued),
        "native_oracle_dependency_tasks_newly_journalled": sum(task['entity'] == 'oraclePriceUpdates' for task in queued),
        "native_oracle_dependency_expansion": native_oracle_expansion,
        "accounting_tasks_newly_journalled": sum(task['id'] in accounting_task_ids for task in queued),
        "accounting_expansion": accounting_plan,
        "shared_tasks_reused_as_already_scheduled_not_necessarily_complete": reused_shared,
        "observed_account_market_pairs": sum(row["protocol"] == "v2" for row in exposure_rows),
        "observed_v1_account_index_token_pairs": sum(row["protocol"] == "v1" for row in exposure_rows),
        "observed_v1_shared_dependency_tokens": sorted(v1_tokens), "v1_per_account_log_queries_planned": 0,
        "resolved_shared_markets": len(dependencies["market_ids"]),
        "resolved_shared_tokens": len(dependencies["tokens"]),
        "unresolved_market_mappings": dependencies["unresolved_market_mappings"],
        "accounts_table": {"path": accounts_ref, "rows": len(inventory), "sha256": digest(accounts_body), "bytes": len(accounts_body)},
        "observed_exposures_table": {"path": exposures_ref, "rows": len(exposure_rows), "sha256": digest(exposures_body), "bytes": len(exposures_body)},
        "checksum_case_helper": checksum_evidence, "inputs": inputs, "coverage": coverage, "gaps": gaps,
        "limitations": ["Unscanned or deferred chunks can contain additional eligible accounts.",
            "Prehistory/undated accounts are recovery candidates, not automatically in-window training examples.",
            "Other exposures are dependencies only when present in observed position changes; unresolved historical market mappings remain gaps.",
            "Completed account queries still require native ordering, opening-state, claims/cash and cross-version reconciliation.",
            "Derived EIP55 spelling is query formatting, never a fabricated account or source-observed spelling."]}
    store.save("manifests/cohort-discovery.json", {**manifest, "journal_status": "pending"})
    # Persist assignments before appending tasks. A crash followed by new source
    # pages must resume these exact batches, never regroup the growing population.
    state = {**state, "schema_version": 2, "planned_query_spellings": sorted(prior_planned),
             "account_batches": batches, "frozen_query_scope": frozen_scope,
             "last_snapshot_id": snapshot_id, "last_account_count": len(inventory),
             "scheduled_only_not_extracted": True}
    store.save(STATE_PATH, state)
    for task in queued:
        store.append("manifests/related-tasks.jsonl", task)
    # The source inventory is journalled first; only now may these spellings be
    # considered scheduled. It does not mark any account query as complete.
    state["planned_query_spellings"] = sorted(prior_planned | {value for batch in batches for value in batch["account_in"]})
    state["account_batches"] = [{**batch, "journal_status": "complete"} for batch in batches]
    if accounting_markers is not None:
        state.update(accounting_markers)
    store.save(STATE_PATH, state)
    manifest["journal_status"] = "complete"
    store.save("manifests/cohort-discovery.json", manifest)
    store.save(f"manifests/cohort-discovery/{snapshot_id}.json", manifest)
    return manifest
