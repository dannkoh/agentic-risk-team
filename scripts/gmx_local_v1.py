"""GMX V1 declarative sources and lossless, offline event adapters.

No network or file writes occur here. The shared runner owns requests, raw evidence,
checkpoints, header retrieval, and disk limits. Historical Vault ABI/topic constants
are copied from the verified reference handoff's gmx-audit/v1 evidence. This is a
known signature decoder, not an assertion that all deployed regimes are verified.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterator

CHAIN_ID = 42161
VAULT = "0x489ee077994b6658eafa855c308275ead8097c4a"
RPC_URL = "https://arb1.arbitrum.io/rpc"
GRAPH_URL = "https://api.goldsky.com/api/public/project_cmgptuc4qhclc01rh9s4q554a/subgraphs/gmx-arbitrum-stats/synts-stats-230627214534-0265e1f/gn"
SOURCE_COMMIT = "33dc3c034ee6e41d0c892b7c08dba6333c593203"
HISTORICAL_BOUNDARIES = [
    {"kind": "incident", "date": "2025-07-09", "precision": "UTC-calendar-day-only",
     "source": "docs/gmx-data-audit.md", "exact_block": None},
    {"kind": "phaseout", "date": "2025-07", "precision": "calendar-month-only",
     "source": "https://docs.gmx.io/docs/archived/trading-v1/", "exact_block": None},
]
# Later price/funding updates or exceptional Vault events are retained. They do not
# establish ordinary trading after phaseout or an artificial migration into V2.
TOKENS = {
    "BTC": "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f",
    "ETH": "0x82af49447d8a07e3bd95bd0d56f35241523fbab1",
}
PRICE_FIELDS = ["id", "token", "value", "timestamp", "blockNumber", "period"]
FUNDING_FIELDS = ["id", "token", "startFundingRate", "startTimestamp", "endFundingRate", "endTimestamp", "timestamp", "period"]
POSITION_EVENTS = {"IncreasePosition", "DecreasePosition", "UpdatePosition", "ClosePosition", "LiquidatePosition", "UpdatePnl"}
CHARGE_EVENTS = {"CollectMarginFees", "CollectSwapFees"}
CASH_CONTEXT_EVENTS = {"BuyUSDG", "SellUSDG", "Swap", "DirectPoolDeposit"}


def epoch(value: Any) -> int:
    if isinstance(value, (int, float)):
        if int(value) != value:
            raise ValueError("Time boundaries must be whole seconds")
        return int(value)
    return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())


def _months(start: int, end: int, breaks: tuple[int, ...] = ()) -> Iterator[tuple[int, int]]:
    while start < end:
        d = datetime.fromtimestamp(start, timezone.utc)
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        stop = min(end, int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp()))
        stop = min([stop] + [b for b in breaks if start < b < stop])
        yield start, stop
        start = stop


def _bounds(config: dict) -> tuple[int, int, int]:
    start = epoch(config["study_start_utc"])
    end = epoch(config["study_end_exclusive_utc"])
    if config.get("followup_end_exclusive_utc") is None:
        raise ValueError("Freeze followup_end_exclusive_utc before planning")
    followup = epoch(config["followup_end_exclusive_utc"])
    if not 0 < start < end <= followup:
        raise ValueError("Expected study_start < study_end <= followup_end")
    if int(config.get("chain_id", CHAIN_ID)) != CHAIN_ID:
        raise ValueError("This V1 adapter supports Arbitrum One only")
    return start, end, followup


def _scope(start: int, study_start: int, study_end: int) -> str:
    return "prehistory" if start < study_start else "followup" if start >= study_end else "study"


def graph_tasks(config: dict, tokens: dict[str, str] | None = None) -> list[dict]:
    """Monthly source inventory, including August 2021 price context.

    enum_fields tells a literal GraphQL serializer that period is an enum. A
    variable-based GraphQL request should instead use the proper *_filter input
    type, whose JSON values remain ordinary strings. Prices use period:any; daily
    funding buckets are supplemental, never exact update-time accrual inputs.
    """
    study_start, study_end, followup = _bounds(config)
    context_start = min(epoch("2021-08-01T00:00:00Z"), study_start)
    tasks = []
    source_tokens = TOKENS if tokens is None else tokens
    for asset, token in source_tokens.items():
        if len(token) != 42 or not token.startswith("0x"):
            raise ValueError(f"Invalid token address for {asset}")
        int(token[2:], 16)
    for start, end in _months(context_start, followup, (study_start, study_end)):
        for asset, token in source_tokens.items():
            for entity in ("chainlinkPrices", "fastPrices", "fundingRates"):
                funding = entity == "fundingRates"
                tasks.append({
                    "id": f"v1-{entity}-{asset}-{start}-{end}",
                    "protocol": "v1", "chain_id": CHAIN_ID,
                    "entity": entity, "table": "market_state" if funding else "oracle_observations",
                    "service": "gmx-legacy-goldsky", "url": GRAPH_URL,
                    "dialect": "graph", "root_field": entity,
                    "fields": list(FUNDING_FIELDS if funding else PRICE_FIELDS),
                    "where": {"token": token, "period": "daily" if funding else "any", "timestamp_gte": start, "timestamp_lt": end},
                    "filter_type": {"chainlinkPrices": "ChainlinkPrice_filter", "fastPrices": "FastPrice_filter", "fundingRates": "FundingRate_filter"}[entity],
                    "enum_fields": ["period"], "order_by": "id", "page_size": 500,
                    "time_field": "timestamp", "start": start, "end": end,
                    "scope": _scope(start, study_start, study_end), "asset": asset,
                    "source_commit": SOURCE_COMMIT,
                    "account_scope": "shared-market-inputs",
                    "quality_limitations": ["funding_bucket_end_is_hour_rounded", "not_exact_accrual_path"] if funding else ["same_token_second_can_overwrite", "not_final_vault_min_max", "publication_time_unknown"],
                })
    return tasks


def chain_tasks(config: dict) -> list[dict]:
    """All events of one GMX Vault, not all Arbitrum activity.

    Account, position key and index token are unindexed event data: retaining all
    Vault events is necessary for an unbiased eligible-account inventory and fee/
    pool context. First task starts at chain block zero so absence before the first
    Vault activity can be checked. This is not an invented flat account balance.
    """
    start, end, followup = _bounds(config)
    intervals = [(0, start)] + list(_months(start, followup, (end,)))
    tasks = []
    for lo, hi in intervals:
        task = {
            "id": f"v1-vaultLogs-all-{lo}-{hi}", "protocol": "v1", "chain_id": CHAIN_ID,
            "entity": "vaultLogs", "table": "v1_vault_events",
            "service": "arbitrum-public-rpc", "url": RPC_URL, "dialect": "rpc_logs",
            "address": VAULT, "start": lo, "end": hi, "time_field": "timestamp",
            "scope": _scope(lo, start, end), "order_by": "native-log-order",
            "initial_block_span": int(config.get("v1_initial_block_span", 1000)),
            "maximum_block_span": int(config.get("v1_maximum_block_span", 1_000_000)),
            "target_response_bytes": 2_000_000,
            "account_scope": "all-vault-account-events-and-shared-state",
            "decision_tokens": list(TOKENS.values()),
            "quality_limitations": ["router_order_history_separate", "cash_settlement_receipts_separate", "historical_configuration_unresolved", "unknown_event_signatures_retained", "source_indexer_raw_url_unverified"],
        }
        if lo == 0:
            task["from_block"] = 0
        if not 1 <= task["initial_block_span"] <= task["maximum_block_span"]:
            raise ValueError("Invalid V1 block span configuration")
        tasks.append(task)
    return tasks


def initial_tasks(config: dict, reference_root: Any = None) -> list[dict]:
    """Shared runner entry point. reference_root is accepted for compatibility."""
    tasks = graph_tasks(config) + chain_tasks(config)
    for task in tasks:
        task["historical_boundaries"] = [dict(boundary) for boundary in HISTORICAL_BOUNDARIES]
    return tasks


def log_request(task: dict, start: int, span: int, end: int) -> dict:
    """JSON-RPC payload for [start, min(start + span, end)); end is exclusive."""
    if start < 0 or span < 1 or end <= start:
        raise ValueError("Invalid log range")
    return {"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs", "params": [{
        "address": task.get("address", VAULT), "fromBlock": hex(start),
        "toBlock": hex(min(start + span, end) - 1),
    }]}


def adaptive_span(current: int, *, response_bytes: int = 0, row_count: int = 0,
                  success: bool = True, maximum: int = 1_000_000,
                  target_bytes: int = 2_000_000) -> int:
    """Sizing hint after the runner commits success; failed ranges never advance.

    Explicit size/range errors permit subdivision. Transient errors should first
    use the shared bounded retry/backoff policy, not immediate repeated shrinking.
    A single-block failure must remain deferred; this function cannot mark it done.
    """
    if current < 1 or maximum < 1 or response_bytes < 0 or row_count < 0:
        raise ValueError("Invalid range metrics")
    if not success:
        return max(1, current // 2)
    if response_bytes > target_bytes:
        return max(1, min(maximum, int(current * target_bytes / response_bytes)))
    if row_count == 0:
        return min(maximum, current * 8)
    if response_bytes < target_bytes // 3 and row_count < 2000:
        return min(maximum, current * 2)
    return min(maximum, current)


def _integer(value: Any) -> int:
    return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)


def validate_logs(task: dict, logs: list[dict], start: int, end: int) -> None:
    """Reject partial, removed, foreign, duplicate or out-of-bound returned logs.

    A valid empty result closes only this concrete RPC range. It does not certify
    that the provider or the full study is complete. The runner must commit the
    entire raw response before it advances to the next contiguous block.
    """
    if not isinstance(logs, list) or not 0 <= start < end:
        raise ValueError("Expected a list and an exclusive block range")
    seen = set()
    for log in logs:
        if log.get("removed") is not False:
            raise ValueError("Removed status must be explicitly false")
        if log.get("address", "").lower() != task.get("address", VAULT).lower():
            raise ValueError("Foreign contract log")
        block = _integer(log["blockNumber"])
        if not start <= block < end:
            raise ValueError("Log outside requested block interval")
        tx_index, log_index = _integer(log["transactionIndex"]), _integer(log["logIndex"])
        if tx_index < 0 or log_index < 0:
            raise ValueError("Invalid native log ordering")
        for field in ("transactionHash", "blockHash"):
            value = log[field]
            if not isinstance(value, str) or len(value) != 66 or not value.startswith("0x"):
                raise ValueError(f"Invalid {field}")
            int(value[2:], 16)
        identity = (log["transactionHash"].lower(), log_index)
        if identity in seen:
            raise ValueError("Duplicate native log identity")
        seen.add(identity)
        if not isinstance(log.get("topics"), list) or not log["topics"]:
            raise ValueError("Missing topic signature")
        for topic in log["topics"]:
            if not isinstance(topic, str) or len(topic) != 66 or not topic.startswith("0x"):
                raise ValueError("Invalid event topic")
            int(topic[2:], 16)
        data = log.get("data")
        if not isinstance(data, str) or not data.startswith("0x") or (len(data) - 2) % 64:
            raise ValueError("Malformed static ABI event data")
        if data[2:]:
            int(data[2:], 16)


def normalise_row(task: dict, row: dict) -> dict:
    """Enrich indexed source fields without changing raw monetary values."""
    result = dict(row)
    result.update(chain_id=CHAIN_ID, protocol="v1", source_entity=task["entity"],
                  asset=task.get("asset"), source_timestamp_unit="seconds",
                  public_available_at=None, exact_vault_price=False)
    if task["entity"] == "chainlinkPrices":
        result.update(price_provider="legacy_chainlink", value_decimals=8 if row.get("token") in TOKENS.values() else None,
                      observation_resolution="irregular-token-second-indexer")
    elif task["entity"] == "fastPrices":
        result.update(price_provider="legacy_fast_price", value_decimals=None,
                      observation_resolution="irregular-token-second-indexer",
                      units_status="raw-emitted-value-scale-needs-contract-regime-verification")
    elif task["entity"] == "fundingRates":
        result.update(accumulator_denominator="1000000", observation_resolution="daily-bucket",
                      availability_status="hour-rounded-end-not-actual-event-time",
                      eligible_exact_accrual_path=False)
    return result


# Event layouts follow the retained historical ABI and RPC-confirmed selectors.
# Integers decode as decimal strings, preserving uint256 and signed int256 exactly.
EVENT_LAYOUTS = {'0xab4c77c74cd32c85f35416cf03e7ce9e2d4387f7b7f2c1f4bf53daaecf8ea72d': ('BuyUSDG',
                                                                        (('account', 'address'),
                                                                         ('token', 'address'),
                                                                         ('tokenAmount', 'uint256'),
                                                                         ('usdgAmount', 'uint256'),
                                                                         ('feeBasisPoints', 'uint256'))),
 '0x73af1d417d82c240fdb6d319b34ad884487c6bf2845d98980cc52ad9171cb455': ('ClosePosition',
                                                                        (('key', 'bytes32'),
                                                                         ('size', 'uint256'),
                                                                         ('collateral', 'uint256'),
                                                                         ('averagePrice', 'uint256'),
                                                                         ('entryFundingRate', 'uint256'),
                                                                         ('reserveAmount', 'uint256'),
                                                                         ('realisedPnl', 'int256'))),
 '0x5d0c0019d3d45fadeb74eff9d2c9924d146d000ac6bcf3c28bf0ac3c9baa011a': ('CollectMarginFees',
                                                                        (('token', 'address'),
                                                                         ('feeUsd', 'uint256'),
                                                                         ('feeTokens', 'uint256'))),
 '0x47cd9dda0e50ce30bcaaacd0488452b596221c07ac402a581cfae4d3933cac2b': ('CollectSwapFees',
                                                                        (('token', 'address'),
                                                                         ('feeUsd', 'uint256'),
                                                                         ('feeTokens', 'uint256'))),
 '0x34e07158b9db50df5613e591c44ea2ebc82834eff4a4dc3a46e000e608261d68': ('DecreaseGuaranteedUsd',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x112726233fbeaeed0f5b1dba5cb0b2b81883dee49fb35ff99fd98ed9f6d31eb0': ('DecreasePoolAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x93d75d64d1f84fc6f430a64fc578bdd4c1e090e90ea2d51773e626d19de56d30': ('DecreasePosition',
                                                                        (('key', 'bytes32'),
                                                                         ('account', 'address'),
                                                                         ('collateralToken', 'address'),
                                                                         ('indexToken', 'address'),
                                                                         ('collateralDelta', 'uint256'),
                                                                         ('sizeDelta', 'uint256'),
                                                                         ('isLong', 'bool'),
                                                                         ('price', 'uint256'),
                                                                         ('fee', 'uint256'))),
 '0x533cb5ed32be6a90284e96b5747a1bfc2d38fdb5768a6b5f67ff7d62144ed67b': ('DecreaseReservedAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0xe1e812596aac93a06ecc4ca627014d18e30f5c33b825160cc9d5c0ba61e45227': ('DecreaseUsdgAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0xa5a389190ebf6170a133bda5c769b77f4d6715b8aa172ec0ddf8473d0b4944bd': ('DirectPoolDeposit',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0xd9d4761f75e0d0103b5cbeab941eeb443d7a56a35b5baf2a0787c03f03f4e474': ('IncreaseGuaranteedUsd',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x976177fbe09a15e5e43f848844963a42b41ef919ef17ff21a17a5421de8f4737': ('IncreasePoolAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x2fe68525253654c21998f35787a8d0f361905ef647c854092430ab65f2f15022': ('IncreasePosition',
                                                                        (('key', 'bytes32'),
                                                                         ('account', 'address'),
                                                                         ('collateralToken', 'address'),
                                                                         ('indexToken', 'address'),
                                                                         ('collateralDelta', 'uint256'),
                                                                         ('sizeDelta', 'uint256'),
                                                                         ('isLong', 'bool'),
                                                                         ('price', 'uint256'),
                                                                         ('fee', 'uint256'))),
 '0xaa5649d82f5462be9d19b0f2b31a59b2259950a6076550bac9f3a1c07db9f66d': ('IncreaseReservedAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x64243679a443432e2293343b77d411ff6144370404618f00ca0d2025d9ca9882': ('IncreaseUsdgAmount',
                                                                        (('token', 'address'),
                                                                         ('amount', 'uint256'))),
 '0x2e1f85a64a2f22cf2f0c42584e7c919ed4abe8d53675cff0f62bf1e95a1c676f': ('LiquidatePosition',
                                                                        (('key', 'bytes32'),
                                                                         ('account', 'address'),
                                                                         ('collateralToken', 'address'),
                                                                         ('indexToken', 'address'),
                                                                         ('isLong', 'bool'),
                                                                         ('size', 'uint256'),
                                                                         ('collateral', 'uint256'),
                                                                         ('reserveAmount', 'uint256'),
                                                                         ('realisedPnl', 'int256'),
                                                                         ('markPrice', 'uint256'))),
 '0xd732b7828fa6cee72c285eac756fc66a7477e3dc22e22e7c432f1c265d40b483': ('SellUSDG',
                                                                        (('account', 'address'),
                                                                         ('token', 'address'),
                                                                         ('usdgAmount', 'uint256'),
                                                                         ('tokenAmount', 'uint256'),
                                                                         ('feeBasisPoints', 'uint256'))),
 '0x0874b2d545cb271cdbda4e093020c452328b24af12382ed62c4d00f5c26709db': ('Swap',
                                                                        (('account', 'address'),
                                                                         ('tokenIn', 'address'),
                                                                         ('tokenOut', 'address'),
                                                                         ('amountIn', 'uint256'),
                                                                         ('amountOut', 'uint256'),
                                                                         ('amountOutAfterFees', 'uint256'),
                                                                         ('feeBasisPoints', 'uint256'))),
 '0xa146fc154e1913322e9817d49f0d5c37466c24326e15de10e739a948be815eab': ('UpdateFundingRate',
                                                                        (('token', 'address'),
                                                                         ('fundingRate', 'uint256'))),
 '0x3ff41bdde87755b687ae83d0221a232b6be51a803330ed9661c1b5d0105e0d8a': ('UpdatePnl',
                                                                        (('key', 'bytes32'),
                                                                         ('hasProfit', 'bool'),
                                                                         ('delta', 'uint256'))),
 '0x25e8a331a7394a9f09862048843323b00bdbada258f524f5ce624a45bf00aabb': ('UpdatePosition',
                                                                        (('key', 'bytes32'),
                                                                         ('size', 'uint256'),
                                                                         ('collateral', 'uint256'),
                                                                         ('averagePrice', 'uint256'),
                                                                         ('entryFundingRate', 'uint256'),
                                                                         ('reserveAmount', 'uint256'),
                                                                         ('realisedPnl', 'int256')))}


def normalize_log(task: dict, log: dict) -> dict:
    """Decode one known Vault log; preserve unknown signatures without guessing.

    Timestamp stays None until a matching block header is joined. Receiving a log
    does not establish historical public information availability. Each event is
    one source row; pool/fee context is not multiplied onto every position event.
    """
    result = {
        "id": f"{CHAIN_ID}:{log['transactionHash'].lower()}:{_integer(log['logIndex'])}",
        "chain_id": CHAIN_ID, "protocol": "v1", "contract": log["address"].lower(),
        "transactionHash": log["transactionHash"], "blockHash": log["blockHash"],
        "blockNumber": _integer(log["blockNumber"]),
        "transactionIndex": _integer(log["transactionIndex"]),
        "logIndex": _integer(log["logIndex"]), "timestamp": None,
        "source_entity": "vaultLogs", "event_name": None,
        "native_order_verified": True, "timestamp_status": "requires-matching-header",
        "public_available_at": None, "abi_status": "unknown-event-signature",
        "data_raw": log["data"], "topics_raw": list(log["topics"]),
        "decision_asset": None, "is_btc_eth_event": None,
        "table_role": "unclassified_vault_context", "scope": task.get("scope"),
    }
    layout = EVENT_LAYOUTS.get(log["topics"][0].lower())
    if not layout:
        return result
    name, fields = layout
    result["event_name"] = name
    data = log["data"][2:]
    if len(log["topics"]) != 1 or len(data) != 64 * len(fields):
        result["abi_status"] = "known-signature-unexpected-layout"
        return result
    decoded = {}
    try:
        for index, (field, kind) in enumerate(fields):
            word = data[index * 64:(index + 1) * 64]
            value = int(word, 16)
            if kind == "address":
                if value >= 2 ** 160:
                    raise ValueError("Nonzero ABI address padding")
                decoded[field] = "0x" + word[-40:].lower()
            elif kind == "bytes32":
                decoded[field] = "0x" + word.lower()
            elif kind == "bool":
                if value not in (0, 1):
                    raise ValueError("Noncanonical ABI bool")
                decoded[field] = bool(value)
            elif kind == "uint256":
                decoded[field] = str(value)
            elif kind == "int256":
                decoded[field] = str(value - 2 ** 256 if value >= 2 ** 255 else value)
            else:
                raise ValueError("Unsupported static ABI type")
    except ValueError as exc:
        result.update(abi_status="invalid-known-layout", decode_error=str(exc))
        return result
    result.update(decoded)
    result["abi_status"] = "matched-retained-historical-signature"
    result["table_role"] = "position_events" if name in POSITION_EVENTS else "charges_and_claims" if name in CHARGE_EVENTS else "cash_movement_context" if name in CASH_CONTEXT_EVENTS else "market_state"
    if "indexToken" in result:
        result["decision_asset"] = next((asset for asset, token in TOKENS.items() if token == result["indexToken"]), None)
        result["is_btc_eth_event"] = result["decision_asset"] is not None
    # Events containing only a reusable key remain unresolved until joined to the
    # account/indexToken-bearing event history. They must never be filtered away.
    return result


normalize_row = normalise_row


def gap_inventory() -> list[dict]:
    return [
        {"code": "v1_raw_graphql_url_unverified", "component": "account_activity", "action": "Use resumable contract-filtered Vault RPC logs; keep searching official deployment evidence only if RPC capacity proves insufficient."},
        {"code": "v1_router_order_history_pending", "component": "orders", "action": "Retain Vault executions; add versioned PositionRouter and OrderBook request/update/cancel/refund events separately before claiming request-time gate completeness."},
        {"code": "v1_shared_price_paths_incomplete", "component": "prices", "action": "Collect price:any pages; add collateral and other concurrent index tokens from discovered exposures. Indexed token-second prices do not preserve every oracle log."},
        {"code": "v1_funding_bucket_availability", "component": "market_state", "action": "Use actual UpdateFundingRate logs for exact update times and the denominator 1e6; keep daily endpoint-rounded buckets only as supplemental observations."},
        {"code": "v1_starting_state_requires_replay", "component": "state_anchors", "action": "Replay retained Vault events from block zero and validate emitted poststates; retain unresolved per-position or shared pool state rather than assuming flat balances."},
        {"code": "v1_historical_rules_and_deployments_pending", "component": "rules", "action": "Match event signatures by raw data and preserve unknowns. Verify deployed implementation, pricing selection, mutable fees/margin rules, incident and closure boundaries separately."},
        {"code": "v1_cash_settlement_boundary_pending", "component": "cash_movements", "action": "Link selected receipt transfers and router settlement events; a Vault fee or swap is not proof of full wallet equity or complete cash flows."},
        {"code": "v1_cross_version_portfolio_pending", "component": "account_state", "action": "Join discovered accounts to complete V2 histories; until reconciled describe the Vault portfolio boundary explicitly."},
    ]
