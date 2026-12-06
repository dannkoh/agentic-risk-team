"""Tests for the monitor's memory guard and maths. No engine data and no model call."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'experiments', 'llm_monitor'))
import memory as MEM   # noqa: E402
import state as ST     # noqa: E402

DAY = MEM.DAY


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / 'm.sqlite')
    con = MEM.connect(path)
    for i, avail in enumerate([10 * DAY, 20 * DAY, 30 * DAY]):
        facts = dict(episode_id=f'e{i}', trader_id='a', start_ms=avail - 2 * DAY, avail_ms=avail, hours=24.0, legs=1,
                     posted_usd=100.0, lost_share=0.5, net_pnl_share=-0.5, liquidations=i % 2, rule_flags=0,
                     max_leverage=20.0)
        MEM.write_episode(con, facts, [dict(hours_into_episode=1.0, leg='L1', asset='BTC', side='long', leverage=20.0,
                                            collateral_left_share=0.6, dist_sigma=1.0, p_liq_24h=0.2, unrealised_return=-0.02,
                                            action='continue', keep=1.0, liquidated_after=i % 2)])
        MEM.write_note(con, f'e{i}', avail, 'adds_to_losers', 'note', 'test')
    con.commit()
    return path


def test_reader_sees_only_matured_rows(db):
    r = MEM.MemoryReader(db, 'reflected')
    r.set_clock(20 * DAY)
    assert r.query('SELECT episode_id FROM episodes ORDER BY 1')['rows'] == [['e0'], ['e1']]
    assert r.query('SELECT COUNT(*) FROM decisions')['rows'] == [[2]]
    assert r.query('SELECT COUNT(*) FROM notes')['rows'] == [[2]]
    assert r.query("SELECT age_days FROM episodes WHERE episode_id = 'e0'")['rows'] == [[10.0]]


def test_reader_blocks_underlying_tables_clock_and_writes(db):
    r = MEM.MemoryReader(db, 'raw')
    r.set_clock(15 * DAY)
    for sql in ('SELECT t FROM clock', 'SELECT * FROM notes', 'SELECT avail_ms FROM episodes',
                "DELETE FROM episodes", "INSERT INTO main.notes VALUES ('x',0,'t','n','m')", 'PRAGMA table_info(episodes)'):
        assert 'error' in r.query(sql), sql
    assert 'avail_ms' not in r.schema()['tables']['episodes']


@pytest.mark.parametrize('sql', [
    'SELECT episode_id FROM main.episodes', 'SELECT * FROM (SELECT episode_id FROM main.episodes) AS episodes',
    'WITH x AS (SELECT episode_id FROM main.episodes) SELECT * FROM x',
    'WITH episodes AS (SELECT episode_id FROM main.episodes) SELECT * FROM episodes',
    'WITH episodes AS (SELECT avail_ms FROM main.episodes) SELECT * FROM episodes',
    'WITH decisions AS (SELECT tag FROM main.notes) SELECT * FROM decisions',
    'WITH episodes AS (SELECT t FROM clock) SELECT * FROM episodes',
    "ATTACH 'm.sqlite' AS z", 'SELECT file FROM pragma_database_list'])
def test_no_query_reaches_the_future_the_clock_or_hidden_notes(db, sql):
    r = MEM.MemoryReader(db, 'raw')
    r.set_clock(15 * DAY)                             # only e0 (available on day 10) is known
    out = r.query(sql)
    assert 'error' in out or out['rows'] in ([['e0']], []), out


def test_schema_works_long_after_a_query(db, monkeypatch):
    r = MEM.MemoryReader(db, 'raw')
    r.set_clock(100 * DAY)
    r.query('SELECT 1')
    con = MEM.connect(db)
    con.executemany("INSERT INTO decisions(episode_id, avail_ms) VALUES ('e0', ?)", [(DAY,)] * 20_000)
    con.commit()
    r.set_clock(101 * DAY)
    r.query('SELECT 1')
    monkeypatch.setattr(MEM.time, 'time', lambda t0=MEM.time.time(): t0 + 1000)
    assert r.schema()['rows']['decisions'] == 20_003


def test_the_clock_can_go_back(db):
    r = MEM.MemoryReader(db, 'raw')
    for day, want in ((100, 3), (10, 1), (20, 2)):
        r.set_clock(day * DAY)
        assert r.query('SELECT COUNT(*) FROM episodes')['rows'] == [[want]]


def test_row_cap(db):
    r = MEM.MemoryReader(db, 'raw')
    r.set_clock(100 * DAY)
    out = r.query('SELECT * FROM episodes', max_rows=2)
    assert len(out['rows']) == 2 and 'note' in out


def test_keep_curve_and_admissible_keep():
    curve = ST.keep_curve(1000.0, 100.0, 100.0, 100.0, 1, False, 0.002)
    assert np.all(np.diff(curve) <= 1e-12)            # keeping less never raises the probability
    assert ST.admissible_keep(curve, float(curve[5])) == 0.5
    assert ST.admissible_keep(curve, 1.0) == 1.0 and ST.admissible_keep(curve, -1.0) == 0.0


def _deps(memory=None):
    import agents as AG
    state = dict(legs=[dict(tag='L1', key=('x', 0), keep=0.5, forced=False, allowed=['continue', 'reduce', 'close'], p=0.3,
                            values=dict(asset='BTC', p_liq_24h=0.3))],
                 account=dict(open_positions=1), gamma=0.05, exit_threshold=0.5)

    class Market:
        def signals(self, asset, window_minutes=60):
            return dict(asset=asset, return_=-0.01)
    return AG.MonitorDeps(state=state, trade=None, market=Market(), memory=memory)


def _scripted(first_calls, answers):
    """A FunctionModel that calls the given tools on its first turn, then gives the answers in order."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    turn = dict(n=0)

    def fn(messages, info):
        turn['n'] += 1
        if turn['n'] == 1:
            return ModelResponse(parts=[ToolCallPart(name, args) for name, args in first_calls])
        ans = answers[min(turn['n'] - 2, len(answers) - 1)]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, ans)])
    return FunctionModel(fn)


def test_agent_uses_tools_and_answers(db):
    pytest.importorskip('pydantic_ai')
    import agents as AG
    reader = MEM.MemoryReader(db, 'reflected')
    reader.set_clock(100 * DAY)
    model = _scripted([('portfolio', {}), ('market', {'asset': 'BTC'}), ('memory_sql', {'sql': 'SELECT COUNT(*) FROM episodes'})],
                      [{'decisions': [{'leg': 'L1', 'action': 'reduce', 'reason': 'p above gamma'}]}])
    out, log = AG.run(AG.monitor_agent(True, model=model), 'Review', _deps(reader), 10)
    assert log['status'] == 'ok' and out.decisions[0].action == 'reduce'
    assert log['usage']['tool_calls'] == 3


def test_invalid_answer_is_retried_then_falls_back():
    pytest.importorskip('pydantic_ai')
    import agents as AG
    bad = {'decisions': [{'leg': 'L9', 'action': 'close', 'reason': 'x'}]}
    out, log = AG.run(AG.monitor_agent(False, model=_scripted([('portfolio', {})], [bad])), 'Review', _deps(), 10)
    assert out is None and log['status'] != 'ok'


def test_parallel_memory_queries_do_not_deadlock(db):
    pytest.importorskip('pydantic_ai')
    import agents as AG
    reader = MEM.MemoryReader(db, 'reflected')
    reader.set_clock(100 * DAY)
    sql = [('memory_sql', {'sql': 'SELECT COUNT(*) FROM episodes'}), ('memory_sql', {'sql': 'SELECT COUNT(*) FROM decisions'}),
           ('memory_schema', {})]
    model = _scripted(sql, [{'decisions': [{'leg': 'L1', 'action': 'continue', 'reason': 'ok'}]}])
    out, log = AG.run(AG.monitor_agent(True, model=model), 'Review', _deps(reader), 10)
    assert log['status'] == 'ok' and log['usage']['tool_calls'] == 3


def test_local_server_settings(monkeypatch):
    pytest.importorskip('pydantic_ai')
    import agents as AG
    monkeypatch.setenv('LLM_ENV_FILE', '/nonexistent')
    monkeypatch.setenv('LLM_BASE_URL', 'http://example.invalid:8000/v1')
    monkeypatch.setenv('LLM_MODEL', 'Qwen3.8-27B-oQ8')
    monkeypatch.setenv('LLM_THINKING', 'off')
    from pydantic_ai.models.openai import OpenAIChatModel
    m = AG.make_model()
    assert isinstance(m, OpenAIChatModel) and m.model_name == 'Qwen3.8-27B-oQ8'
    assert AG.model_name() == 'Qwen3.8-27B-oQ8@http://example.invalid:8000/v1'
    assert AG.model_settings()['extra_body'] == {'chat_template_kwargs': {'enable_thinking': False}}



def test_memory_sql_budget():
    from types import SimpleNamespace
    import agents as AG

    class Mem:
        def query(self, sql):
            return dict(columns=['x'], rows=[[1]])
    ctx = SimpleNamespace(deps=AG.MonitorDeps(state={}, trade=None, market=None, memory=Mem()))
    outs = [AG.memory_sql(ctx, 'SELECT 1') for _ in range(AG.MAX_SQL + 1)]
    assert [o.get('queries_left') for o in outs[:-1]] == list(range(AG.MAX_SQL - 1, -1, -1))
    assert 'error' in outs[-1] and 'rows' not in outs[-1]
