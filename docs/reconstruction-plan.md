# BTC/ETH reconstruction plan

Prepared 17 September 2026. **Planning proposal for discussion.** The checks below inspect existing local data; no simulation, full-population replay, acquisition or model training was performed. Numerical assumptions below are recommendations, not adopted settings.

The experiment follows observed GMX exposure instructions in a simplified Binance perpetual environment. Its first deliverable should be an auditable account ledger under deterministic hard constraints. A learned risk gate and position monitor come after that accounting is verified. It will not reproduce actual GMX or Binance account earnings.

## 1. What the existing data supports

The final [coverage report](/Users/daniel/Datasets/gmx-arbitrum/_control/reports/coverage-matrix.csv), [delivery status](/Users/daniel/Datasets/gmx-arbitrum/_control/reports/delivery-status.json), [dictionary](/Users/daniel/Datasets/gmx-arbitrum/_control/reports/data-dictionary.md) and [account manifest](/Users/daniel/Datasets/gmx-arbitrum/_control/manifests/account-preparation.json) were read. Use manifest-listed files from generation `3f7e1e57403d77aa308de1a8`, manifest SHA256 `960a2856c054ff7840fb706e3649fd3d87b591dc4f2c9c9fb2b6141b41b04c19`. Do not glob superseded generations.

The coverage report has 4,703 complete rows: 4,699 selected GMX acquisition tasks, two minute-candle series and two funding series. Delivery marks acquisition and preparation complete, while explicitly leaving reconstruction ordering requirements unsatisfied. These statements are compatible: completing the agreed extraction does not supply missing native V2 chronology or simulated portfolios.

The prepared package contains 17,134,751 distinct source-value records and 237,636 account addresses. These include state, requests and fee evidence, not that many trades. Shared Binance tables supply 5,385,600 BTC/ETH one-minute candles and 11,220 funding observations across prehistory, study and follow-up. The study is **[2021-09-13, 2026-09-13) UTC**, followed by one day through **2026-09-14 exclusive**. The four existing symbol-days of finer data are optional sensitivity material, not five years of second-level coverage. The selected histories do not describe each account's complete multi-asset wealth; the experiment allocates separate hypothetical capital to BTC/ETH.

Read-only narrow-column queries and bounded account selections established:

| Unit and scope | Count | Interpretation |
|---|---:|---|
| Study V1 positive-size increases | 1,089,900 | Candidate gate requests |
| Study V2 positive-size increases | 1,259,003 | Candidate gate requests |
| Combined study increase candidates | **2,348,903** | Upper candidate pool before source-order/accounting eligibility; not training examples |
| Study V1 / V2 positive-size reductions | 801,113 / 935,930 | Partial and full reductions together |
| Study explicit V1 liquidation logs | 34,862 | Additional terminal instructions; not all liquidation-origin V1 closures |
| All retained V2 position changes | 2,312,799 | Includes zero-delta observations and follow-up |
| V2 position changes with one matching `OrderExecuted` | 2,312,758 | Same executions represented in two tables; 41 lack this metadata |
| V2 distinct position keys / accounts | 179,541 / 121,010 | Keys can be reused across lifecycles |
| Accounts in the combined candidate stream, all phases | 232,338 | At least one nonzero change or explicit V1 liquidation |
| Candidate accounts seen in both versions / both assets / both | 21,623 / 33,836 / 9,253 | Activity overlap, not proof of simultaneous holdings |

No global count of reconstructed lifecycles, replay-eligible accounts or final decision examples is asserted. The cheap counts are source eligibility screens, not an accounting result. The 1,932 untimed V1 records are unallocated `CollectSwapFees` context; required V1 position actions have timestamps and native order.

Supporting checks are retained outside the delivered dataset: [joint SQL and results](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/joint-checks.json), [V1 findings](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/v1/findings.md), and [V2 findings](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/v2/findings.md). V1 inspected 238 events from four accounts and verified 95 action/state pairs; V2 inspected 190 changes from five accounts. A follow-up read of 1,799 V1 rows for three accounts established cross-version overlaps. The separate 493-row combined account sample overlaps these selections and must not be added as independent evidence. Queries used bounded memory and existing Parquet files; they did not replay account cash.

## 2. From source observations to instructions and lifecycles

### Identity and deduplication

Retain `source_namespace`, `source_identity`, `payload_sha256`, raw/page references and hashes. Identical query occurrences are provenance, not repeated executions. Conflicting payload versions must be resolved or excluded, not both executed.

For V1, native action identity is `42161:<transaction_hash>:<log_index>` in namespace `chain:42161:native-log`. One transaction can contain several actions. Use `IncreasePosition`, `DecreasePosition` and explicit `LiquidatePosition` as primary action records. `UpdatePosition`, `ClosePosition`, `UpdatePnl` and collected-fee records support those actions; they are not extra simulated trades or cash flows.

For V2, use the qualified position-change identity, such as `42161:v2:positionChanges:<id>`, as the primary execution identity. Join execution metadata through `(chain, protocol, order_key)` with verified cardinality and matching account, market, position, direction, timestamp and delta. All 2,312,758 observed matches pass these checks. The 41 unmatched changes remain executed-change evidence, with missing order metadata explicit; they require the other size/order checks for admission. Do not union `tradeActions` into a second fill stream. Created, updated, cancelled and frozen orders are not additional executions.

**Proposed instruction granularity: each executed nonzero change is one arriving instruction.** There are 15,979 matched executed rows with TWAP annotations; preserve `twapGroupId`, `numberOfParts` and child order links without coalescing executed children into an invented parent fill. Grouping an entire submitted TWAP order would be a different instruction model. Zero-USD-delta increases/decreases remain source context and do not request simulated exposure.

This is an **execution-conditioned instruction stream**: it excludes unexecuted trading intentions. An instruction arrives at its source execution timestamp. Do not backdate its final executed amount/status to `OrderCreated`, or present this as original order-submission timing.

### Separate source and simulated positions

Use a source slot containing `(chain, protocol, contract_or_market, position_key)`, with validated account, index asset, collateral and direction. V1's contract is the Vault; V2 uses the market address. Both protocols derive reusable keys from position attributes. A lifecycle adds its observed zero-to-positive opening identity; an unanchored segment gets an explicit carry-in identity. V2 `positionLifecycleId` is a useful indexer annotation to validate, not an unquestioned primary key. Preserve separate BTC/ETH, long/short, collateral, market and V1/V2 legs under one simulated account balance.

The source book always advances, including when the simulated gate rejects an increase or the monitor has already closed the simulated leg. Source size is not simulated quantity.

| Source observation | Source before/after and resulting instruction |
|---|---|
| V1 Increase + same-operation Update | Update supplies post-size; pre-size = post-size − delta. One increase. |
| V1 Decrease + Update | Pre-size = post-size + delta. Reduce simulated surviving quantity by `delta / pre-size`. |
| V1 Decrease + Close | Close emits stored **pre-close** size; validate it against delta, derive post-size zero and full-close fraction one. |
| V1 Liquidate | Terminal stored size is pre-liquidation; derive source post-size zero. One forced source close. |
| V2 increase / decrease | `source_size_usd_raw` is the post-state convention: pre-size = post-size − delta for increase, or + delta for decrease. Validate recurrence and nonnegative state. |

Use source USD integers at scale `1e30`. **Proposed reduction fraction is USD delta / source pre-USD size**, applied to surviving simulated coin quantity. A verified source full close clears it exactly. Token fraction is a material alternative: one real V2 reduction has USD fraction approximately `0.75000000000000002678`, versus token fraction `40229/53638 ≈ 0.75000932175`. Preserve both as diagnostics, rather than silently switching units.

For example, V1 account `0x5f799f365fa8a2b60ac0429c48b153ca5a6f0cf8`, transaction `0x66a329f5797c03f4da724dff1047f9f38d579f06e74032f38e4587cd59ecc7bc`, logs 6–7, reduces source size from $2,260.9189924992 to $1,260.9189924992. Its exact fraction is `78125000000/176634296289`. The paired Update establishes this even without replaying the original opening. Exact identities and raw values are in the [V1 examples](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/v1/examples.json) and [V2 examples](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/v2/account-examples.json).

After intervention, fractions still refer to the source book: if source +100 was accepted, another +100 rejected, and source later reduces 100/200, reduce the surviving simulated quantity by 50%. Do not close the entire simulated leg. Flat reductions have no fill or fee; later increases are fresh requests.

### Ordering, boundaries and source liquidations

V1 orders by `(block_number, transaction_index, log_index)`. Account `0x891f8e531f89465cf7b6b4cd3e6323ffb07ebf23` adds, closes and reopens the same key within second `1634889505`, but in three ordered blocks. The close and reopening belong to separate lifecycles.

V2 position changes have timestamps and blocks but no native transaction/log indices. Different blocks resolve many same-second cases. However, 8,872 account/block groups contain 18,138 changes across 2,668 accounts; 1,414 same-position/block groups contain 2,973 changes. These are ambiguity candidates, not a claim that every group is unresolvable. Even distinct-position increases can compete for shared margin. The combined stream has 30,459 account/second collision groups, many resolvable by existing order; this is not the unresolved count.

Use existing authenticated order when available. A uniquely justified state-consistent order may be labelled **derived**, never native; per-position consistency alone cannot order independent account legs. Default to stopping eligibility for the affected shared-account trajectory before a genuinely unresolved, order-sensitive group. Skipping it and carrying on would leave unknown cash and exposure. Do not sort by hash or source ID to create history. A declared batch admission rule is an alternative to discuss.

V2 first-block checks found 179,510 keys with one initial observation, all increases with zero implied pre-state, and 31 keys with tied initial observations. Arbitrary ID sorting creates misleading apparent missing starts. Separately, 61,746 keys have repeated zero-implied-pre increases: reuse candidates, not a certified lifecycle count.

V1 provides a real boundary-open example: account `0x597da53a39ea634be355e6028136b5e5f28c25d9` opened before study start and closed 77 seconds afterward. Preserve that source carry-in. The proposed simulated-flat start below intentionally does not import its holdings or collateral.

Explicit V1 Liquidate and matched V2 `orderType=7` provide source-liquidation evidence; there are 95,585 such matched V2 executions across all phases. V1's retained Vault code also has a liquidation path emitting ordinary Decrease + Close without Liquidate. Therefore some closure origins remain unknown. A source forced close and a breach of our simulated margin rules need different reason codes; neither imports GMX liquidation PnL or fees.

## 3. Proposed assumptions to discuss

All choices in this table remain **proposals**. The existing fee reference deliberately leaves simulation costs undecided.

| Decision | Recommended initial default and reason | Material alternative |
|---|---|---|
| Capital | **10,000 / 50,000 / 250,000 USDT**, with 50,000 the illustrative central scenario. Exogenous values, one capital grant, no top-ups; never use future maximum exposure or profit. Preserve requested notional. Treat 1 source USD as 1 simulated USDT. | A predeclared causal sizing rule using only an initial/past window, excluded from evaluation. |
| Starting holdings | Begin simulated accounts **flat at the study boundary**, keeping source carry-in separately for fractions. Later increases are fresh requests. This avoids inventing opening quantities/cost basis and admits locally anchored reductions. | Replay prehistory from a fixed earlier capital grant, or restrict to causally established flat anchors; both change the evaluated population/start. |
| Shared margin | Initial margin **10%**, maintenance **5%** of gross marked notional across separate legs, no hedge offsets. Accept a whole increase only if its post-fill, post-cost equity covers initial margin. Notional and reserved margin are not cash spent. | More conservative fixed 20%/10%; partial resizing would be a separately specified policy. |
| Breach / exhaustion | At each minute open, after intervening funding and before instructions, flatten all legs if gross exposure is positive and equity ≤ maintenance. Recheck after fills. Keep negative cash; flat nonpositive-equity accounts are absorbing. A failed increase alone is rejection, not exhaustion. | Partial deleveraging or another declared breach rule. No implicit capital reset. |
| Timing / observability | Source arrival `t` queues to **strictly next minute boundary `b`**; gate, hard check and fill occur there. Use the minute opening trade price as an assumed observable quote, plus adverse slippage. Trailing features require `completed_at_ms <= b−60,000`, a one-bar availability embargo. | Decide at `t`, reserve margin and fill later; that requires additional pending-order rules. |
| Intraminute uncertainty | Minute-observed maintenance only. No current-bar high/low/close at the decision. Do not infer an exact joint BTC/ETH path from OHLC. Flag possible intraminute breaches separately if useful. | Existing finer sample for sensitivity, without extrapolating second-level completeness. |
| Commission / execution | **5 basis points commission per fill**, **1 bp adverse slippage**, and **zero additional forced-close surcharge**. Ordinary costs still apply to forced exits. These are research constants, not a historical exchange tariff. | Higher fixed costs or a declared capacity limit; constant slippage can understate large-order impact. |
| Funding | Apply each historical signed rate once at its exact recorded settlement timestamp to holdings immediately before it. Use the latest completed perpetual trade-candle close for notional valuation. | A different explicit eligibility/publication-lag convention; do not substitute an undeclared mark-price series. |
| Unsupported source state / order | Flat reductions can be no-ops despite missing older opening history. If a surviving simulated leg needs an unresolved fraction, or shared-account order is consequential and unresolved, stop that account path and censor affected outcomes. | Explicit conservative batch policy or a narrower anchored cohort. Never guess from simulated size. |
| Source liquidation | Treat positively identified liquidation as an external full-close instruction for its matching simulated leg, even if simulated margin is healthy. Already-flat close is a no-op; preserve unknown origin where necessary. | Censor at source liquidation, with the resulting selection disclosed. |

Delay is greater than zero and at most 60 seconds. Instructions queued to the same boundary follow established source chronology; each sees the already processed simulated prefix. The opening quote is an execution/observability assumption, not proof that a trader could achieve that exact historical fill. Source post-state is available to the normalizer for fractions/audit; later source events, realised PnL and eventual order outcomes are not pre-decision risk features.

Funding uses recorded millisecond timing, including observed offsets such as +5 ms. A settlement exactly at `b` precedes fills at `b`; a settlement just afterward sees those fills. Do not round to an eight-hour grid, prorate payments or turn missing values into zero. Future realised funding rates are excluded from features. The baseline assumes the rate becomes available when its settlement is posted; historical publication latency is not established. The [official funding explanation](https://www.binance.com/en/support/faq/detail/360033525031) and [funding-history API](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Get-Funding-Rate-History) support signed settled-rate accounting, not a historical forecast series.

## 4. Reference accounting and bounded pilot

For signed quantity `q`, weighted entry `A` and common reference price `P`, use high-precision decimal arithmetic from exact source strings:

```text
unrealised PnL = q × (P − A)
accepted increase quantity = side × source USD notional / simulated fill
realised PnL on reduction = signed closed quantity × (fill − A)
funding cash flow = −q immediately before settlement × funding valuation price × rate
cash = initial capital + realised PnL + funding − commissions − extra forced charges
equity = cash + sum(unrealised PnL)
initial / maintenance margin = respective rate × sum(abs(q) × P)
```

Adverse fills are higher for buys and lower for sells, including closing trades. Commission is charged on absolute executed coin quantity × fill price. Increases update weighted entry; reductions leave the remaining entry unchanged. Slippage is already represented by the fill and must not be debited a second time. Reserved margin is capacity, not another cash balance deduction. Full closes set quantity and unrealised PnL to zero. Declare precision and rounding tolerance; do not quietly introduce exchange lot-size assumptions.

At boundary `b`: post intervening settlements against their eligible holdings; update both asset quotes together; check maintenance; then process queued source instructions sequentially with a post-fill check. Between boundaries the baseline has funding events but no continuous maintenance engine. Risk-reducing closes are not blocked by initial margin. The reference gate uses only hard constraints; no ML intervention is part of this first replay.

### Eight proposed accounts

Choose cases for accounting structure, not future profitability or eventual survival. All exact source examples and candidate intervals are retained in the bounded-check artifacts.

| Account | Case to exercise |
|---|---|
| `0x5f799f365fa8a2b60ac0429c48b153ca5a6f0cf8` | October 2021 V1 repeated increases, partial/full reductions, key reuse and liquidation; July 2023 opposite ETH directions across V1/V2. |
| `0x891f8e531f89465cf7b6b4cd3e6323ffb07ebf23` | October 2021 ordered same-second close/reopen; separate BTC long, BTC short and ETH long. |
| `0x9b973cb2850441ddd656b64fc254608790e299da` | October 2021 large increases and partial reductions; useful for hard-capital rejection checks. |
| `0x597da53a39ea634be355e6028136b5e5f28c25d9` | Study-boundary carry-in/full close, then reopening; verify proposed flat-start/no-op treatment. |
| `0x105c9731bed2cdb23c4a007bf9d9048998981d69` | November 2023 concurrent ETH short and BTC long, with a source liquidation; both V1 and V2 history under this address. |
| `0x9f7198eb1b9ccc0eb7a07ed228d8fbc12963ea33` | June 2024 V1 ETH long alongside V2 BTC long; V2 repeated increases, partial reductions and distinct market identities. |
| `0xf485e2ee7c695a2cf391ccb8361da7119e726902` | August 1–8, 2023 simple opening and full source liquidation. |
| `0xb38302e27bae8932536a84ab362c3d1013420cb4` | July 13 / August 1, 2023 missing execution metadata and same-block collisions: explicit ambiguity/exclusion control. |

For `0x105c…`, fully observed source ETH-short and BTC-long episodes overlap from **2023-11-15 17:11:16 UTC to 2023-11-16 19:33:56 UTC**. A separate [cross-version check](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/reconstruction-plan-20260917/v1/cross-protocol-overlap.md) establishes V1 ETH-long/V2 BTC-long overlap for `0x9f7198…` strictly inside **2024-06-21 11:55:00–11:56:08 UTC**, and V1 ETH-short/V2 ETH-long overlap for `0x5f799…` inside **2023-07-20 02:16:44–15:09:18 UTC**. These witnesses use positive source states and strictly overlapping block intervals, not address membership alone.

Freeze at most two contiguous windows per account, each at most 30 days and 2,000 canonical source actions, with a 20,000-action total cap. Prefer one-week cases, expanding backward to include the already observed opening when needed to exercise overlap. Load **all BTC/ETH legs and both protocols** for each selected account/window, plus bounded source state anchors outside it. The current example extracts are not complete pilot inputs.

Each pilot window is a separately identified accounting test initialized flat with its declared capital; it is not a fragment silently spliced into a continuous training trajectory. A later full run uses the single agreed study-start convention. Include actual increase instructions inside the test window when testing simulated overlap: source carry-in alone does not seed simulated holdings. Synthetic fixtures cover a rejected increase followed by a fractional reduction, monitor-reduction composition, independent simulated breach and exact funding-boundary timing. Fixtures are tests, never additional historical accounts.

Produce one readable journal per case/scenario with source instruction and lifecycle IDs, source/decision/settlement times, ordering quality, accept/reject/no-op reason, source fraction, signed quantities and entry before/after, quote/fill, realised/unrealised PnL, commission, funding, cash, equity, initial/maintenance requirements and available margin. Keep rejected/no-op instructions visible. Summarize per-case admission and censoring reasons.

Acceptance checks:

1. Exactly one instruction per admitted nonzero primary exposure change, plus identified source liquidation; zero-delta context is not an exposure request. Support joins do not multiply actions or fees. Source state is identical across capital scenarios.
2. Independently sum cash postings and reconcile cash/equity. Opening notional and released margin are not cash flows. Constant-price round trips lose only declared commission/slippage.
3. Quantity conservation, weighted entry, partial fractions and exact full-close zero hold after rejected increases and prior monitor reductions. Separate legs never disappear through silent netting.
4. Funding signs are correct for long/short, positive/negative/observed-zero rates; each `(run, leg, settlement identity)` posts once. Test flat holdings, exact-boundary fills and millisecond offsets.
5. Every accepted increase passes the full post-cost margin check; rejected increases leave simulated quantity and cash unchanged, with no fill/fee. Maintenance exits, negative cash and exhaustion follow the declared rule.
6. Unresolved consequential ordering produces an explicit stopped path. Perturbing future candles/funding cannot change earlier states or decisions. Repeat runs produce identical ordered journals within declared numeric precision.
7. Independently hand-check one repeated-increase/partial-close account case and one funding-boundary case. Publish failures rather than enlarging the run until these pass.

## 5. From accounting to learning data

Reuse Parquet and DuckDB; no new database platform is needed. Keep the price/funding tables shared and use manifest-pinned joins. Proposed minimal outputs:

| Table | Key and purpose |
|---|---|
| `source_instructions` | Qualified primary execution identity + payload version; source slot/lifecycle, pre/post sizes, fraction, terminal reason, source order and provenance. Retain TWAP links separately from instruction identity. |
| `source_lifecycles` | Slot + observed opening identity, or explicit carry-in segment ID; anchors, closures and eligibility/censor reasons. No inferred opening or closing merely from extraction boundaries. |
| `replay_journal` | `(run_id, account, event_sequence)`; instruction, funding and margin events, fills and cash postings. Run config identifies capital/policy/assumption and input hashes. |
| `position_states` | `(run_id, account, leg_id, event_sequence)`; sparse per-leg state changes and valuation references. |
| `account_snapshots` | `(run_id, account, decision_or_clock_id)`; pre-decision and active-minute totals, deterministic hard checks and trajectory state. Gate and monitor examples can initially be views. |
| `outcomes` | `(snapshot_id, target_definition_version, horizon)`; future outcomes and censoring, kept separate from feature columns. |

Config and split manifests are small metadata files. Partition/batch by account for stateful processing; keep chronological order inside each account. Do not create every wallet × every minute of five years or copy candles per wallet. Preserve cash/state across inactive spans. Check every minute and process all relevant funding while any simulated leg remains open; only flat inactive spans may be skipped. Benchmark the bounded pilot before choosing worker count; local CPU is available, but memory and output size should set concurrency. No full-run ETA is justified by these inspection timings.

**Deterministic calculations** provide pre-trade cash/equity, per-leg quantities, gross exposure, concentration, initial/maintenance buffers, estimated fill costs and proposed post-fill margin. The hard constraint is a calculation, not an ML forecast.

**Past-only features** may use those pre-decision states, prior accepted/rejected source instructions, past funding already posted and trailing returns/volatility/volume from available completed candles. Maintain explicit feature cutoffs; do not join eventual PnL, future source actions, realised future funding, future episode length or current-bar high/low/close into features. Source audit fields and outcome tables remain separate.

**Risk targets require discussion.** A practical first proposal is account maintenance-breach risk and maximum equity drawdown over one hour; eight or 24 hours are material alternatives. Anchor horizons at simulated decision time `b`, not source arrival `t`; define drawdown measurement and the minute observation clock before labels. Recommend reference continuation with later source instructions under the same hard policy for the first account-trajectory target. Freezing the current book without later instructions answers a different question; do not mix the labels. Historical future instructions are treated as externally fixed even when our hypothetical decisions change wealth—trader adaptation is outside this experiment.

Hard-rejected requests have a deterministic admission failure, not an observed accepted-exposure risk outcome. Do not label them safe/unsafe from the no-fill path; counterfactual acceptance needs a separately defined feasible branch. The reference trajectory supplies accounting and supervised outcome candidates; evaluating an ML gate or monitor later requires replaying its changed positions/cash, not merely copying reference labels.

Keep account-level follow-up through source leg closures. Study-period decisions may use the reserved follow-up day's source instructions, prices and funding to complete outcomes; that day does not contribute new study decision examples. Right-censor examples whose full chosen horizon exceeds available follow-up or crosses unresolved source order/state or required market/funding gaps. Do not shorten horizons silently or label incomplete follow-up as survival. No forced close is invented at the dataset end.

Use chronological train/validation/test periods, train-only preprocessing and purge labels crossing split boundaries, with an embargo at least the maximum forecast horizon. All capital variants and duplicated representations of the same source event stay in the same fold. Decide whether the primary question is future activity of known accounts or generalization to unseen accounts; an account holdout is required for the latter. Related scenarios and overlapping horizons are not independent people/examples for uncertainty estimates.

## 6. Implementation sequence after discussion

1. Agree capital, flat-start policy, margin/breach rules, clock/costs, USD reduction fraction and unresolved-order treatment. Choose target horizon and treatment of later source actions before producing labels.
2. Implement only the bounded reference accounting pilot and inspect its journals against the acceptance checks.
3. Once it passes, canonicalize and replay admitted full account histories in resumable batches; publish separate counts for records, executions, lifecycles, accounts, decisions and exclusions.
4. Freeze accounting outputs, construct past-only features and censored outcomes, then perform chronological learning and subsequent gate/monitor policy evaluation.

This plan and its supporting local inspections complete the current assignment. Parameter adoption, pilot replay, full reconstruction and ML remain subsequent work.
