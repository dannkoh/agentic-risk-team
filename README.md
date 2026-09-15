# Cryptocurrency Agentic Risk Team

A CS8001 coursework project on risk management for cryptocurrency perpetual-futures accounts. Proposed exposure changes come from an external trading process. The risk team assesses both position and account risk.

**Current collection scope, 15 September 2026:** the [final GMX/Binance collection handover](docs/gmx-binance-collection-handover.md) directs the existing Mac Studio agent to prepare three datasets: GMX BTC/ETH activity, Binance perpetual trade candles, and funding/fee evidence. It supersedes conflicting acquisition requirements below and in older reports. Position reconstruction and simulation are later work; the existing evidence archive remains frozen.

## Status

Design stage. A published account export has undergone a consistency audit. The approved official S3 pilot completed 46 metadata HTTP attempts, listed 901 unique keys and downloaded three objects in three GET attempts, transferring 35,723,884 bytes. Broader listings remain partial. The node-data bucket is in Tokyo (`ap-northeast-1`) and the archive bucket is in Northern Virginia (`us-east-1`). Archive decoding and the bounded sample audit are complete; model development and evaluation remain pending.

## Components

| Component | Role |
|---|---|
| Pre-exposure gate | Combine calculated limits with learned risk forecasts before accepting additional exposure. |
| Live monitor | Reassess open positions and choose permitted risk actions. |
| Reflection memory | Store reviewed outcomes for retrieval during later monitoring decisions. |

The [design note](docs/design.md) records the working architecture, audit findings and unresolved choices.

## Observed sample

The selected interval is 27 September 2025 from 10:00 to 11:00 UTC. The hourly node files contain 197,172 fills, including 197,170 inside the interval across 4,581 accounts, and 211,086 funding deltas across 72,728 accounts. The daily asset-context file contains 306,331 rows for 213 coins, with 12,780 rows inside the selected hour.

The five accounts selected by fill count have 23,743 perpetual fills and 13,185 spot fills. Spot fills remain preserved but are excluded from perpetual arithmetic. Of 421 account-symbol series, 410 connect exactly in native file order; 298 strict quantity mismatches across the other 11 series are only 1e-10 to 8e-10 in magnitude. All series start with an existing position and remain open at the sample boundary. The sample has zero openings, zero full closures and 18 reversals. Native order remains a conditional chronology assumption. Another 45 funded account-symbol pairs have no fills in the selected hour, so fill histories alone do not establish complete account exposure.

Four complete measured key-days imply hypothetical annual raw volumes of 257–419 GB and roughly $27–44 for one acquisition pass at the checked source-region rates, excluding tax, retries and unmeasured metadata transfer. A decimal 1 TB local disk with an 800 GB allocation holds about 1.9–3.1 years of raw data at those rates, or 119–195 days if all decoded text is also retained. Decoded text alone extrapolates to 1.24–2.03 TB per year. These are sample-based run rates, not verified historical coverage or training-compute estimates. Local retention incurs no AWS storage rent. The candidate common span is only 345 calendar days, includes at least one missing asset-context date and has not had every node hour verified; neither a complete common year nor five years is established.

## Next step

For work on the Mac Studio, use the [current collection handover](docs/gmx-binance-collection-handover.md) and [source/evidence transfer instructions](docs/gmx-mac-studio-transfer.md). The handoff branch includes the code, reports and a verified reference-evidence archive. Future bulk downloads remain outside Git.

The [active recovery and experiment-readiness report](docs/gmx-experiment-readiness.md) records the additional data recovered after source selection, the required evidence for each experiment, and limitations on any eventual performance claim. The saved candidate decisions separate historical inputs from later outcomes; no model or policy-performance result has been produced.

The [GMX collection decision](docs/gmx-collection-decision.md) completes the endpoint and training-data requirements review. It recommends public indexed account history, records the roles of the HTTP peers and Oracle fallbacks, and distinguishes calendar coverage from the preceding state and follow-up needed for each example. The subsequent targeted recovery is complete; a platform-wide backfill has not been started. No paid provider was used.

The [five-year coverage review](docs/long-history-coverage.md) demonstrates real GMX v1/v2 account executions spanning September 2021–September 2026 and Perp v2 records extending the earlier Perp history beyond 2022. The subsequent [GMX data audit and budget](docs/gmx-data-audit.md) adds daily activity coverage, complete observed position episodes, real liquidations and fee checks. It distinguishes free public reads from optional paid extraction, and indexed table sizes from a complete raw dataset. Prioritise GMX for a rolling five-year collection with explicit version, market and incident labels; use Perp v1/v2 for history beginning in December 2020. The completed [Perp v1 pilot](docs/perp-v1-pilot.md) remains the bounded 20-trader reconstruction proof. Full multi-year account reconstruction and historical risk inputs are not yet certified. Synthetic account generation is out of scope, and Binance is not an account-history alternative. The [alternative-source review](docs/data-alternatives.md) retains earlier evidence and source limits.

Establish starting account state, complete cash movements, historical margin inputs and reliable chronology before defining account-risk labels. Market observations lack historical publication timestamps, so backward timestamp alignment alone does not prove information was available at a decision. Further chargeable S3 downloads or paid provider subscriptions require an explicitly approved plan with costs and limits. The authorised public read-only GMX checks require no AWS login or subscription.

## Development

The pilot uses Python 3.9 or later and a local virtual environment. Boto3 handles S3 and its CRT extra supports browser-based AWS login credentials. LZ4 decoding is streamed with bounded chunks and cumulative processing charges; adapters follow the inspected node JSONL and asset-context CSV schemas.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/s3_pilot.py offline-audit
```

Generated evidence is in `.local/s3-pilot/report.md`, `.local/s3-pilot/manifest.json` and `.local/s3-pilot/audit.json`. Local plans preserve both approvals; source notes, pricing evidence and decoded caches support the findings. The report distinguishes synthetic tests from observed archive results. Rerunning `offline-audit` uses no AWS access: it verifies raw SHA-256 hashes, reuses matching observed caches or rebuilds them within the remaining processing budget, then refreshes derived evidence while preserving cumulative ledgers.

Before a live operation, record the user's explicit approval reference, selected provider and profile in the corresponding local plan. Plans are bound to their output directory and cumulative ledger. Do not mark a plan approved merely to run a command. The metadata plan is approved and its cumulative ledger records 46 of the permitted 100 HTTP attempts. The inventory command is:

```sh
.venv/bin/python scripts/s3_pilot.py inventory --plan .local/s3-pilot/metadata-plan.json
```

The script uses explicit pages of at most 100 keys and at most three pages per prefix per invocation. Narrow a previously approved prefix with `--prefix s3://BUCKET/PREFIX/`; resume a partial listing with that single prefix and `--continuation-token TOKEN` from the manifest. The saved ceiling includes all wire attempts, pagination, retries and redirects across reruns. No CLI paginator, recursive bucket listing or object download is used by inventory. A named `--profile` must match the approved plan. Bucket HEAD requests returned 403 with usable region headers; approved Requester Pays prefix listings then succeeded. Other authentication, access and resource failures stop the invocation with a sanitized record. Preserve the ledger when retrying.

An executable download plan must have `kind: download`, `approved: true`, an `approval_reference`, `credential_provider` (`normal_sdk` or `profile`), the approved `profile`, `output_directory`, `operations: [GetObject]`, `max_requests` (at most 20), `max_attempts_per_call` (at most two), `max_objects` (at most ten), `max_transfer_bytes` (at most 268435456), `max_processing_bytes` (at most 2147483648), `selected_interval_utc` and an exact `objects` list copied from inventory. Every object requires its bucket, key, region, stored_bytes, etag and observed STANDARD storage_class; retain version_id if exposed. The completed sample plan permits at most three objects and six GET attempts, with a 256 MiB transfer ceiling and 2 GiB processing ceiling. Its three exact keys and costs were separately approved. The command below reuses verified local copies:

```sh
.venv/bin/python scripts/s3_pilot.py sample-download --plan .local/s3-pilot/download-plan.json
```

Downloaded raw objects remain unchanged under `.local/s3-pilot/raw/`. Full stored size is reserved on every GET attempt, including failed attempts; received bytes are tracked separately. The cumulative processing limit covers raw copying, hash verification, decoded bytes and charged cache reads. Source hashes and native line references link derived findings to retained objects. Increasing limits requires renewed approval and a new plan bound to a new output directory; never reset an existing ledger to reuse its approval. Request estimates exclude unknown metadata egress and tax; actual billed transfer can differ from received bytes.

Keep raw data, credentials and generated outputs outside version control.
