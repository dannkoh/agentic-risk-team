"""The monitoring agent and the reflection agent (Pydantic AI). The model is a setting, not code: LLM_MODEL in the
repository .env, e.g. 'deepseek:deepseek-chat' or 'anthropic:<model>', with that provider's key.

Monitoring agent tools                      Reflection agent tools
  portfolio()       held positions, account,  episode()        the finished episode's facts and the
                    risk settings, last trade                  monitor's decisions with their outcomes
  market(asset, w)  signals over a window     market(asset, w) signals at the episode's end
  memory_schema()   tables and row counts     memory_schema()
  memory_sql(sql)   one SELECT on memory      memory_sql(sql)
The agent chooses which tools to call and how often, within ``UsageLimits`` (requests per decision). Its answer is
a typed object; a wrong answer is sent back for a retry, and if it still fails the caller falls back to the
deterministic monitor. Long tool histories are compacted within a run (``compact``).
"""
import dataclasses
import json
import os
from dataclasses import dataclass
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.capabilities import ProcessHistory
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from pydantic_ai.usage import UsageLimits

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
KEEP_RECENT_TOOL_RESULTS = 4
COMPACT_ABOVE_CHARS = 12_000
MAX_SQL = 4                       # memory queries per run; past it the tool asks for the answer (Qwen otherwise loops)


def load_env(path=None):
    """KEY=VALUE lines of the repository .env into os.environ (variables already set win)."""
    path = path or os.environ.get('LLM_ENV_FILE', os.path.join(REPO, '.env'))
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def model_name():
    """The model as recorded in logs: the provider string, or '<model id>@<base url>' for a local server."""
    load_env()
    name = os.environ.get('LLM_MODEL', 'deepseek:deepseek-chat')
    base = os.environ.get('LLM_BASE_URL')
    return f'{name}@{base}' if base else name


def make_model():
    """A Pydantic AI model: a provider string (LLM_MODEL=deepseek:deepseek-chat, anthropic:<model>, ...), or, when
    LLM_BASE_URL is set, an OpenAI-compatible chat model on that server (e.g. oMLX serving Qwen on the Mac Studio) with
    LLM_MODEL as the server's model id and LLM_API_KEY as its key."""
    load_env()
    base = os.environ.get('LLM_BASE_URL')
    if not base:
        return os.environ.get('LLM_MODEL', 'deepseek:deepseek-chat')
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider
    return OpenAIChatModel(os.environ['LLM_MODEL'],
                           provider=OpenAIProvider(base_url=base, api_key=os.environ.get('LLM_API_KEY') or 'none'))


def model_settings():
    """Per-request settings: timeout (LLM_REQUEST_TIMEOUT, s), temperature 0 and LLM_SEED; LLM_THINKING=off asks a
    Qwen-style server to answer without thinking first."""
    load_env()
    s = {'timeout': float(os.environ.get('LLM_REQUEST_TIMEOUT', 60)), 'temperature': 0.0,
         'seed': int(os.environ.get('LLM_SEED', '0'))}
    if os.environ.get('LLM_THINKING', '').lower() in ('off', '0', 'false', 'no'):
        s['extra_body'] = {'chat_template_kwargs': {'enable_thinking': False}}
    return s


def run_timeout():
    """One whole agent run, in seconds (LLM_RUN_TIMEOUT); a local model needs longer than an API."""
    load_env()
    return float(os.environ.get('LLM_RUN_TIMEOUT', 300))


# ---------- answers ----------

class LegDecision(BaseModel):
    leg: str = Field(description="position tag from portfolio(), e.g. 'L1'")
    action: Literal['continue', 'reduce', 'close']
    reason: str = Field(description='one sentence naming the evidence used')


class MonitorDecision(BaseModel):
    decisions: list[LegDecision]


class Reflection(BaseModel):
    tag: str = Field(description="short snake_case label for the trader's behaviour, e.g. adds_to_losers")
    note: str = Field(description='3-5 sentences: what happened, why, and what a monitor should do next time')


# ---------- dependencies ----------

@dataclass
class MonitorDeps:
    state: dict                 # state.review_state(...)
    trade: Optional[dict]       # the latest order the gate passed, if any
    market: Any                 # state.MarketView
    memory: Any = None          # memory.MemoryReader, or None for the no-memory arm
    sql_used: int = 0


@dataclass
class ReflectDeps:
    episode: dict               # facts row
    decisions: list             # decision rows
    market: Any
    memory: Any
    sql_used: int = 0


# ---------- compaction within one run ----------

def compact(messages):
    """Keep the last few tool results whole; shorten older ones once the run's tool output grows large."""
    spots = [(i, j) for i, m in enumerate(messages) if isinstance(m, ModelRequest)
             for j, p in enumerate(m.parts) if isinstance(p, ToolReturnPart)]
    total = sum(len(str(messages[i].parts[j].content)) for i, j in spots)
    if total <= COMPACT_ABOVE_CHARS or len(spots) <= KEEP_RECENT_TOOL_RESULTS:
        return messages
    messages = list(messages)
    for i, j in spots[:-KEEP_RECENT_TOOL_RESULTS]:
        part = messages[i].parts[j]
        text = part.content if isinstance(part.content, str) else json.dumps(part.content, default=str)
        if len(text) > 300:
            parts = list(messages[i].parts)
            parts[j] = dataclasses.replace(part, content=f'[compacted] {text[:300]} ...')
            messages[i] = dataclasses.replace(messages[i], parts=parts)
    return messages


# ---------- shared tools ----------

def market(ctx: RunContext[Any], asset: str, window_minutes: int = 60) -> dict:
    """Market signals for one asset ('BTC' or 'ETH') over the last window_minutes (5 to 10080): return, high-low
    range, realised and EWMA daily volatility, and volatility relative to its 7-day median."""
    return ctx.deps.market.signals(asset, window_minutes)


def memory_schema(ctx: RunContext[Any]) -> dict:
    """Tables, columns and row counts of the episodic memory (past episodes whose outcomes are already known)."""
    return ctx.deps.memory.schema()


def memory_sql(ctx: RunContext[Any], sql: str) -> dict:
    """Run one SQLite SELECT on the episodic memory and get at most 50 rows. Aggregate or filter to stay small.
    At most 4 queries per review: plan them, and answer once they are used."""
    ctx.deps.sql_used += 1
    if ctx.deps.sql_used > MAX_SQL:
        return dict(error=f'all {MAX_SQL} memory queries are used: do not query again, give your final answer now')
    return dict(ctx.deps.memory.query(sql), queries_left=MAX_SQL - ctx.deps.sql_used)


MONITOR_INSTRUCTIONS = """You are the position monitor of a risk team between traders on GMX, a perpetual-futures exchange, and the exchange. You are called when a trader's positions need review. For each position listed by portfolio() that is not already forced closed, choose:
- continue: leave it as it is;
- reduce: cut it to its admissible_keep share (only when that action is listed as allowed);
- close: close it and return the remaining collateral.
A position can only shrink. Aim to prevent liquidations and large collateral losses while interfering as little as possible, because every cut takes exposure the trader chose. Use the tools to gather what you need, then answer with one decision per position."""

REFLECT_INSTRUCTIONS = """You review a finished trading episode for a risk team's memory. Call episode() first; use market() and the memory tools if they help (for example, the same trader's earlier episodes). Then write a short tag for the trader's behaviour and a note a future position monitor could use. State only what the data shows."""


def _limits(n):
    return UsageLimits(request_limit=n)


def monitor_agent(with_memory, model=None):
    agent = Agent(model or make_model(), deps_type=MonitorDeps, output_type=MonitorDecision,
                  instructions=MONITOR_INSTRUCTIONS, capabilities=[ProcessHistory(compact)], retries={'output': 2})

    @agent.tool
    def portfolio(ctx: RunContext[MonitorDeps]) -> dict:
        """The held positions (tag, size, collateral, leverage, remaining share, distance to liquidation, 24-hour
        liquidation probability, admissible_keep, allowed actions, and your own previous answer for it), the account, the
        trader's id in the memory, the risk settings and the latest order the pre-trade gate passed."""
        st = ctx.deps.state
        return dict(positions={lg['tag']: dict(lg['values'], allowed_actions=lg['allowed'], forced_close=lg['forced'],
                                              your_previous_answer=st.get('previous', {}).get(lg['tag']))
                               for lg in st['legs']},
                    account=st['account'], trader_id=st.get('trader_id'), gamma=st['gamma'], exit_threshold=st['exit_threshold'],
                    latest_order=ctx.deps.trade)

    agent.tool(market)
    if with_memory:
        agent.tool(memory_schema)
        agent.tool(memory_sql)

    @agent.output_validator
    def check(ctx: RunContext[MonitorDeps], out: MonitorDecision) -> MonitorDecision:
        want = {lg['tag']: lg['allowed'] for lg in ctx.deps.state['legs'] if not lg['forced']}
        got = [d.leg for d in out.decisions]
        if sorted(got) != sorted(want):
            raise ModelRetry(f'give exactly one decision for each of {sorted(want)}')
        for d in out.decisions:
            if d.action not in want[d.leg]:
                raise ModelRetry(f'{d.leg}: {d.action} is not allowed; choose from {want[d.leg]}')
        return out
    return agent


def riskiest(decisions, n=200):
    """The n decisions with the highest liquidation probability, in their original (time) order."""
    keep = sorted(range(len(decisions)), key=lambda i: -(decisions[i].get('p_liq_24h') or 0.0))[:n]
    return [decisions[i] for i in sorted(keep)]


def reflection_agent(model=None):
    agent = Agent(model or make_model(), deps_type=ReflectDeps, output_type=Reflection,
                  instructions=REFLECT_INSTRUCTIONS, capabilities=[ProcessHistory(compact)], retries={'output': 2})

    @agent.tool
    def episode(ctx: RunContext[ReflectDeps]) -> dict:
        """The finished episode: its facts and outcome, what the rule would have done at each point, and whether the
        position, left alone, was liquidated afterwards."""
        facts = {k: v for k, v in ctx.deps.episode.items() if not k.endswith('_ms')}     # no absolute times
        return dict(facts=facts, decisions=riskiest(ctx.deps.decisions))

    agent.tool(market)
    agent.tool(memory_schema)
    agent.tool(memory_sql)
    return agent


def run(agent, prompt, deps, request_limit):
    """Run once. Returns (output or None, log dict). Never raises: any failure means 'fall back'."""
    from pydantic_ai import capture_run_messages
    from pydantic_ai.messages import ModelMessagesTypeAdapter
    with capture_run_messages() as sent:
        try:
            r = agent.run_sync(prompt, deps=deps, usage_limits=_limits(request_limit), timeout=run_timeout(),
                               model_settings=model_settings())
        except Exception as e:                               # usage limit, retries exhausted, network, provider
            return None, dict(status=type(e).__name__, error=str(e)[:500],
                              messages=ModelMessagesTypeAdapter.dump_python(sent, mode='json'))
    return r.output, dict(status='ok', usage=dataclasses.asdict(r.usage),
                          messages=json.loads(r.all_messages_json()))
