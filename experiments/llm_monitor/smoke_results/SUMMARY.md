# End-to-end smoke test on CIAI (2026-12-02)

The smoke test ran on the cluster, with a second run on risky reviews. The model was `deepseek:deepseek-chat` through Pydantic AI 2.77. The environment is `$CLUSTER_STORE/venv-agents`, which adds Pydantic AI on top of the project's packages, and the outputs are in `$CLUSTER_STORE/llm_monitor_smoke`.

## What passed

- **Unit tests (7 of 7):**
  - the memory time filter;
  - blocked tables and writes;
  - the row cap;
  - the admissible-keep maths;
  - agent wiring with a scripted model;
  - invalid answer, then retry, then fallback;
  - parallel memory queries.
- **A live model call from a compute node:** CIAI nodes reach the DeepSeek API.
- **Offline equality:** with the model off, the agent arm equals the deterministic monitor to the dollar.
- **Memory build:** 183 episodes and 67,481 decision rows, from 3 shards and 20% of the July–December 2024 episodes.
- **Reflection agent:** 6 of 6 episodes reflected, with tags and notes stored.
- **Monitoring agent:**
  - 36 of 36 calls answered with memory = none, raw and reflected, with no failures.
  - On risky reviews (24-hour liquidation probability of at least 5%), 30 of 30 calls were answered: 29 reductions to the admissible size and 8 continues, of which 1 differed from the deterministic monitor.

## Bugs found and fixed during the smoke test

1. **No time limits:** added a timeout per model request (60 s) and per agent run (300 s).
2. **Shared-connection deadlock:** parallel tool calls deadlocked on one SQLite connection. Queries are now serialised.
3. **Database locked:** the reader's clock update left a transaction open. The reader now runs in autocommit mode, and notes are written by a single writer.
4. **WAL mode on NFS:** WAL fails on `/nfs-stor`, so it was removed.
5. **Unstable position tags:** `L1` could mean a different position at each review. Tags are now stable within an episode.
6. **Misread column:** the agent read `remaining_share` as position size. It is renamed `collateral_left_share`, and the schema tool now describes every column.
7. **Wrong market timing for reflection:** the reflection agent saw the market a day after the episode ended. It now sees the market at the episode's end.

## Tokens and cost

See `usage_report.md`. Mean per call:

| Agent | Input tokens | Output tokens |
|---|---|---|
| Monitor, no memory | 3.2k | 0.22k |
| Monitor, with memory | 9.2–9.4k | 0.43–0.55k |
| Monitor, risky reviews | 13k | not reported |
| Reflection | 29k | 0.8k |

Notes on cost:
- DeepSeek's prompt cache served 58–80% of input tokens.
- One quarter (19,162 episodes) needs about 44.5 agent calls per episode at a 120-minute cadence, or 3.1 if the agent is called only when some position's 24-hour liquidation probability is at least 0.01.

## Open questions

- **The memory teaches imitation.** It is built under the deterministic monitor, so it records that monitor's actions, and the agent cites "comparable cases were reduced". Reviewed positions in this sample were never liquidated afterwards, so `liquidated_after` is always 0. A memory built with no intervention, or a no-intervention outcome column, would show what happens when a position is left alone.
- **Price table:** the prices come from `genai-prices`. DeepSeek's own cost field is lower than that table's estimate.
