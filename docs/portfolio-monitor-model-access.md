# Model access for the portfolio monitor

The existing `--driver model` runner accepts either public API authentication or the supplied Codex subscription transport. Prompts, tool execution, information boundaries, accounting and reflection still belong to this project's monitor. The subscription adapter makes one Responses exchange at a time; it does not start the Codex CLI or add a second agent loop.

Copy `configs/portfolio-monitor-subscription.example.json` to a run-specific configuration and supply the chosen model, its documented context limit, request allowance and total-token allowance. Set `authorised` to true only after those run settings have been selected. The example deliberately has no model or resource defaults. Optional fields are `reasoning_effort`, `codex_home`, and `request_timeout_seconds`.

```sh
cd /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team
PYTHONPATH=scripts /Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python -m gmx_pilot.monitor_run \
  --driver model \
  --config configs/portfolio-monitor-development.json \
  --model-config /absolute/path/to/selected-subscription-settings.json \
  --out /absolute/path/to/a-new-evaluation-directory
```

The delivered shared catalogue is connected through `configs/portfolio-monitor-market-128.json`; see [shared market features](shared-market-features.md). It supplies 128 ordered slots per symbol from completed market history. The earlier imported bundle and its inspection configuration remain preserved. On another machine, use a copied configuration and the runner's `--data-root`, `--expanded`, `--selection` and `--coverage` arguments to locate the saved inputs.

Credentials are read from the selected Codex home's `auth.json` only when a request is made. Expiring tokens can be refreshed through the supplied OAuth flow and persisted atomically with owner-only permissions. Credentials are not stored in the experiment configuration or request ledger. Construction and the offline checks do not read or refresh the real credentials.

The subscription backend differs from the public Responses API. Requests ask for streaming. The adapter accepts a validated Responses stream returned as either `text/event-stream` or the observed `text/plain`, and also validates terminal Responses JSON. It assembles completed output items and requires a terminal response with valid usage before returning anything to the monitor. It preserves function calls and opaque reasoning continuation items. A missing terminal event, unknown usage, interruption or uncertain request does not become a trading decision or an automatic resubmission. API-key runs retain their existing explicit price/dollar accounting; there is no automatic fallback between authentication modes.

`max_requests` counts attempted generation requests. `max_total_tokens` counts reported input plus output tokens and reservations for unresolved requests. Because this backend has no verified `max_output_tokens` request parameter, each new request reserves the entire configured `model_context_limit`; supply the actual model limit, not an arbitrary small number. The local allowance can therefore pause with some unused tokens remaining. It is an experiment control, not a measurement of the account's remaining subscription quota. Subscription dollar cost is reported as unavailable, not as a fabricated zero-cost API charge. `request_timeout_seconds` is a socket timeout, not a generation-duration cap.

The durable request ledger caches completed responses across restart and rejects reuse of an identifier with changed inputs. An uncertain call must be reconciled before retrying that identifier. Keep existing run directories immutable: changes to code, configuration or data require a new output directory. The new transport modules are included in the runner's source pins.

Offline verification uses synthetic credentials and HTTP streams. A subsequent user-authorised live check succeeded with GPT-6 Astra using the saved Codex subscription credentials: two successful model exchanges performed a simulated ETH reduction and finished one review with the 128-feature inputs. The first live attempt exposed an overly strict response Content-Type check; this was corrected without changing prompts or accounting. Prior uncertain attempts remain preserved with unknown usage. Results and reproduction are recorded in the workspace's `outputs/live-codex-check/REPORT.md`. This verifies a bounded integration, not a full model evaluation or future quota availability.

Reproduce the relevant offline checks from the repository:

```sh
PYTHONPATH=scripts:tests /Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python -m unittest \
  test_gmx_codex_transport test_gmx_model_runtime test_gmx_monitor_runtime test_gmx_monitor_run
```

The authentication approach follows the user's supplied module. OpenAI documents subscription sign-in separately from API-key billing in its [Codex authentication documentation](https://developers.openai.com/codex/auth). The current [Codex request implementation](https://github.com/openai/codex/blob/main/codex-rs/codex-api/src/common.rs) and [Responses streaming documentation](https://developers.openai.com/api/docs/guides/streaming-responses) inform the wire-format checks; they do not establish this backend as a stable public API contract.
