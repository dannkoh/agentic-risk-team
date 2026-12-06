"""Episodic memory: one SQLite file the agents query with SQL.

Tables (written by code, never by an agent's SQL):
  episodes   one row per finished episode: its computed facts and outcome
  decisions  what the rule would have done to a position, and what happened when the position was left alone. One row at
             a position's first review and one whenever the rule's answer changes
  notes      the reflection agent's tag and note per episode (only the 'reflected' memory shows it)

An agent reads through ``MemoryReader``: an in-memory copy holding only rows whose outcome was already known, with times
turned into ages in days. An authorizer allows only SELECT; anything else (writes, PRAGMA, ATTACH) is refused.
"""
import sqlite3
import threading
import time

DAY = 86_400_000
MAX_ROWS = 50
QUERY_SECONDS = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes(
  episode_id TEXT PRIMARY KEY, trader_id TEXT, start_ms INTEGER, avail_ms INTEGER,
  hours REAL, legs INTEGER, posted_usd REAL, lost_share REAL, net_pnl_share REAL,
  liquidations INTEGER, rule_flags INTEGER, max_leverage REAL);
CREATE TABLE IF NOT EXISTS decisions(
  episode_id TEXT, avail_ms INTEGER, hours_into_episode REAL, leg TEXT, asset TEXT, side TEXT,
  leverage REAL, collateral_left_share REAL, dist_sigma REAL, p_liq_24h REAL, unrealised_return REAL,
  action TEXT, keep REAL, liquidated_after INTEGER);
CREATE TABLE IF NOT EXISTS notes(
  episode_id TEXT PRIMARY KEY, avail_ms INTEGER, tag TEXT, note TEXT, model TEXT);
CREATE INDEX IF NOT EXISTS ep_avail ON episodes(avail_ms);
CREATE INDEX IF NOT EXISTS ep_trader ON episodes(trader_id);
CREATE INDEX IF NOT EXISTS dec_episode ON decisions(episode_id);
CREATE INDEX IF NOT EXISTS dec_avail ON decisions(avail_ms);
"""

DESCRIPTIONS = {
    'episode_id': 'pseudonymous episode id', 'trader_id': 'pseudonymous trader (wallet) id',
    'age_days': 'days since this record\'s outcome became known', 'hours': 'episode length in hours',
    'legs': 'positions opened in the episode', 'posted_usd': 'collateral the trader paid in',
    'lost_share': 'share of posted collateral lost', 'net_pnl_share': 'net profit or loss / posted collateral',
    'liquidations': 'positions liquidated by the exchange', 'rule_flags': 'times the rule would have cut or closed a position (it was left alone)',
    'max_leverage': 'highest leverage seen at a review', 'hours_into_episode': 'review time from episode start',
    'leg': 'position tag, stable within an episode', 'leverage': 'size / collateral',
    'collateral_left_share': 'collateral left after unrealised loss and fees / collateral (1 = untouched, 0 = wiped out)',
    'dist_sigma': 'distance to the liquidation price in daily-volatility units',
    'p_liq_24h': 'barrier probability of liquidation within 24 h, as held', 'unrealised_return': 'price move in the position\'s favour since entry',
    'action': 'what the rule would have done at this review (not applied)', 'keep': 'share the rule would have kept (1 = no cut)',
    'liquidated_after': '1 if this position, left alone, was later liquidated by the exchange', 'tag': 'reflection agent\'s behaviour label',
    'note': 'reflection agent\'s note'}

# what an agent sees: no wallet, no absolute time
VISIBLE = {
    'episodes': ['episode_id', 'trader_id', 'age_days', 'hours', 'legs', 'posted_usd', 'lost_share', 'net_pnl_share',
                 'liquidations', 'rule_flags', 'max_leverage'],
    'decisions': ['episode_id', 'age_days', 'hours_into_episode', 'leg', 'asset', 'side', 'leverage', 'collateral_left_share',
                  'dist_sigma', 'p_liq_24h', 'unrealised_return', 'action', 'keep', 'liquidated_after'],
    'notes': ['episode_id', 'age_days', 'tag', 'note'],
}


def connect(path):
    con = sqlite3.connect(path, timeout=60)
    con.executescript(SCHEMA)
    return con


def write_episode(con, facts, decisions):
    cols = list(facts)
    con.execute(f"INSERT OR REPLACE INTO episodes({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [facts[c] for c in cols])
    con.execute("DELETE FROM decisions WHERE episode_id = ?", (facts['episode_id'],))
    for d in decisions:
        d = dict(d, episode_id=facts['episode_id'], avail_ms=facts['avail_ms'])
        cols = list(d)
        con.execute(f"INSERT INTO decisions({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [d[c] for c in cols])


def write_note(con, episode_id, avail_ms, tag, note, model):
    con.execute("INSERT OR REPLACE INTO notes VALUES (?,?,?,?,?)", (episode_id, avail_ms, tag, note, model))


class MemoryReader:
    """Read-only SQL on a copy holding only the rows known at the clock. ``mode`` 'raw' has no notes table.

    The agent's connection is an in-memory database. Future rows, absolute times, the clock and (in 'raw') the notes are
    not on it, so no query can reach them. The copy is rebuilt when the clock's day changes and shows what was known at
    the start of that day."""

    def __init__(self, path, mode='reflected'):
        self.src = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=60, check_same_thread=False)
        self.tables = ['episodes', 'decisions'] + (['notes'] if mode == 'reflected' else [])
        self.lock = threading.Lock()          # the agent may run several tool calls at once; one connection, one query at a time
        self.con, self.day = None, None
        self.set_clock(0)

    def set_clock(self, t_ms):
        with self.lock:
            day = int(t_ms) // DAY
            if day != self.day:
                self._copy(day * DAY)
                self.day = day

    def _copy(self, t):
        con = sqlite3.connect(':memory:', check_same_thread=False, isolation_level=None)
        for name in self.tables:
            cols = VISIBLE[name]
            con.execute(f"CREATE TABLE {name}({', '.join(cols)})")
            pick = ', '.join('ROUND((:t - avail_ms) / 86400000.0, 1)' if c == 'age_days' else c for c in cols)
            rows = self.src.execute(f'SELECT {pick} FROM {name} WHERE avail_ms <= :t', dict(t=t))
            con.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(cols))})", rows)
        con.set_authorizer(self._auth)
        old, self.con = self.con, con
        if old is not None:
            old.close()

    @staticmethod
    def _auth(action, *_):
        ok = action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION)
        return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY

    def schema(self):
        with self.lock:
            n = {name: self.con.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in self.tables}
        return dict(tables={name: VISIBLE[name] for name in self.tables}, rows=n,
                    columns={c: DESCRIPTIONS[c] for name in self.tables for c in VISIBLE[name] if c in DESCRIPTIONS})

    def query(self, sql, max_rows=MAX_ROWS):
        """Run one SELECT. Errors come back as text so the agent can fix its query."""
        with self.lock:
            return self._query(sql, max_rows)

    def _query(self, sql, max_rows):
        t0 = time.time()
        self.con.set_progress_handler(lambda: int(time.time() - t0 > QUERY_SECONDS), 10_000)   # stop runaway queries
        try:
            cur = self.con.execute(sql)
            cols = [c[0] for c in cur.description or []]
            rows = cur.fetchmany(max_rows + 1)
            cur.close()                                 # release the read snapshot
        except sqlite3.Error as e:
            return dict(error=str(e))
        finally:
            self.con.set_progress_handler(None, 0)      # a stale timer must not stop the next call
        out = dict(columns=cols, rows=[list(r) for r in rows[:max_rows]])
        if len(rows) > max_rows:
            out['note'] = f'more than {max_rows} rows; showing the first {max_rows}. Narrow the query or aggregate.'
        return out
