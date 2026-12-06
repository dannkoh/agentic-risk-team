# Bugs found in `live_monitoring_agent` (commit b9ae9ee)

3 December 2026. Fixed in commit 60a3af3 unless it says otherwise.

## Monitor code: fixed

| Bug | Evidence on the old code | Now |
|---|---|---|
| Memory guard leaks future rows, hidden notes and the replay clock | 5 test queries get through | All 9 test queries blocked: the agent reads a copy with only past rows |
| `memory_schema` crashes when the last query was over 10 s ago | Reproduced | Works |
| `liquidated_after` is always 0 in this sample, because the rule acted first | 0 of 66,243 rows (131 episodes) | 275 of 1,155 rows: positions are left alone, one row per change of the rule's answer |
| `reflect --sample` shares its hash with `build --sample` | Asked 10%, got 49% | 9.6% |
| Monitor sees no trader id and not its own last answer | Read in code | Both shown (tested with a stand-in, no real model) |
| A failed call lets the rule undo the agent's "continue" | Read in code | Behaviour kept (safe), now counted as `fallback_undid_continue` |
| Reflection sees only the first 200 decisions | Read in code | Sees the 200 riskiest |
| `RC_END` can open 2025 data | Read in code | Refused in `real_collateral/common.py` |
| pydantic-ai not pinned, no temperature or seed | Read in code | Pinned to 2.77.*, temperature 0, `LLM_SEED`. Not run with a real model |

Checks: all 18 monitor tests pass with pydantic-ai 2.77.0 (they use a fake model). Full suite 120 pass, 3 skipped without it. The offline agent arm still equals
the rule on 131 episodes. 262 replays match the stored midterm values exactly.

## Monitor code: not changed

- Crypto collateral is treated as fixed dollars. Real but small: it flips 576 of 195,299 position checks (0.3%, 24 files,
  every 2 hours). The midterm's barrier gate uses the same formula, so changing it here would make the two differ.
- The forced-close branch never runs: 0 of 9,264,619 position checks (19,421 episodes, rule + stop, every 15 min).
- Under rule + stop every 15 min, 1,199 positions are liquidated and only 18 were ever reviewed first.

## Table 8 and data scale

- **Returned orders opened fake positions: fixed** (`table8/resubmit.py`). A returned order that belonged to an
  open position now comes back only if that same position is still open. This is a rule choice.
  Replayed on the midterm's 19,421 episodes, weighted, old code then fixed code (positions with no collateral; % liquidations avoided):

  | Policy, returns | Fakes old | Fakes fixed | Avoided old | Avoided fixed |
  |---|---|---|---|---|
  | 10x cap, at once | 801 | 1 | -7.1 | +1.0 |
  | Tree gate 15%, at once | 237 | 0 | -1.8 | +0.6 |
  | Tree gate 47%, at once | 626 | 1 | -5.6 | +0.8 |
  | Random refusal, at once | 258 | 0 | -2.5 | 0.0 |
  | Tree gate 15%, as GMX traders | 209 | 0 | 15.8 | 17.9 |
  | Random refusal, as GMX traders | 531 | 0 | -1.4 | +3.7 |

  The old code reproduces the report's pattern. Tree gate's lead over the cap with GMX-like returns, matched on the orders
  first refused: -0.1 [-1.2, 1.2] with the old code, 2.0 [0.7, 3.4] fixed. A different rule (the leftover returns as a new
  trade with its own share of the collateral) gives 3.6 [2.2, 5.5] but adds positions nobody closes. The report's
  committed tables are from before the fix; a rerun started on the cluster on 3 December (jobs 452829 to 452831). 51 random-refusal positions per run under GMX-like returns still have
  no later trader record on their leg, so nothing closes them.
- **Not changed. Wrong reason given for 19,162 against 19,421 episodes.** `export_episodes.py: kept()` drops episodes cut off by the end
  of the data and those that go flat in the last 24 hours. The report and the data_scale README say it is rows on positions
  already open. 146 cut-off episodes confirmed. The audit explains 278 of 320, 42 remain open.
- **Not changed. Return rate of 60% is probably too high** (audit, not rechecked): executed orders are followed by another about 42% of
  the time anyway, and those are already in the replay.
- **Not changed. A rerun can reuse old output files** (audit, not rechecked). No sign that it happened.
