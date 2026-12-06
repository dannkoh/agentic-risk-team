# Monitoring agent with episodic memory

Built on [Pydantic AI](https://ai.pydantic.dev). The smoke tests are in `smoke_results/` and `smoke_results_qwen/`, the scored run on January to August 2026 in `final_results/` and the check on the 2025 memory year in `veto_check_results/`. Each run writes its per-review log (`decisions-*.jsonl`, `reflect.jsonl`) to its own output folder, outside the repository.

The model is chosen in the repository `.env`:

- **Qwen on the Mac Studio** (oMLX, OpenAI-compatible):
  - `LLM_BASE_URL=http://<host>:8000/v1`, the oMLX server on the local network;
  - `LLM_MODEL=Qwen3.8-27B-oQ6-fp16-mtp`;
  - `LLM_API_KEY=<oMLX key>`.
- **A hosted provider:** remove `LLM_BASE_URL`, then set `LLM_MODEL=deepseek:deepseek-chat` (with `DEEPSEEK_API_KEY`) or `anthropic:<model>` (with `ANTHROPIC_API_KEY`).
- **Optional:**
  - `LLM_THINKING=off` asks Qwen to skip its thinking step. This is 2–5× faster per call in the smoke tests.
  - `LLM_REQUEST_TIMEOUT` and `LLM_RUN_TIMEOUT` set time limits in seconds; the `.env` uses 300 and 900 for the local model.
  - `LLM_SEED` sets the seed. Temperature is always 0.

## How it works

- **Monitoring agent.** At each review it can call four tools: `portfolio()`, `market(asset, window)`, `memory_schema()` and `memory_sql(sql)`. It decides which tools to call and how many times, then returns one action per position: continue, reduce to the admissible size, or close.
- **Reflection agent.** It runs after an episode has finished and matured. It has `episode()`, `market`, `memory_schema` and `memory_sql`. It returns a tag and a note, which code stores in the memory.
- **Episodic memory.** One SQLite file with three tables:
  - `episodes`: facts and outcome, one row per episode;
  - `decisions`: each position at its first review and whenever the rule's answer changes, and whether it was liquidated when left alone;
  - `notes`: the reflection agent's text.
- **Building the memory.** Code replays each episode with nothing cut and writes what the rule would have done and what happened when the position was left alone. The agents only read with SQL.
- **Compaction.** Within one agent run, results of older tool calls are shortened once the run's tool output passes 12k characters. The last four are kept whole.

## Guards (kept minimal)

- **Time filter.** `memory_sql` runs on an in-memory copy holding only rows whose outcome was known by the start of the decision's day, with times as `age_days`. Later rows, absolute times and the clock are not on it. SELECT is the only statement allowed.
- **No dates or absolute prices.** No tool returns them.
- **Row cap.** At most 50 rows per query.
- **Request limit.** `--request-limit` model requests per run (default 10).
- **Fallback.** A failed run or an invalid answer gives the deterministic keep. Positions at the exit threshold close without asking.

## Files

| File | Contents |
|---|---|
| `agents.py` | Both agents, their tools, the answer types, compaction, and `.env` loading |
| `memory.py` | SQLite schema, writes, and the time-filtered read-only reader |
| `state.py` | Position state, barrier probability, admissible keep, market signals |
| `monitor.py` | Replay hooks for the deterministic monitor and the agent monitor, plus the trade recorder |
| `run_monitor.py` | Tasks `build`, `reflect`, `smoke` and `run` |
| `job_monitor.sbatch` | The CIAI job |
| `tests/test_llm_monitor.py` | Tests for the memory time filter and blocking, the row cap, and the keep maths |

## Order on CIAI

Run these in order, each through sbatch:
1. `build` fills the memory. No model calls.
2. `smoke` checks that the agent arm with the model offline equals the deterministic arm.
3. `reflect` adds notes to a sample of episodes.
4. `run` with `--memory none`, `raw` and `reflected` gives the RQ2 and RQ3 arms.

`--screen p` asks the agent only when some position's 24-hour liquidation probability is at least p, which limits cost.
