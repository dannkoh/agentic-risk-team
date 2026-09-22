"""Source chronology and actual replay-clock regressions; synthetic fixtures only."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gmx_pilot.data import Market
from gmx_pilot.sources import normalize, resolve_block
from gmx_pilot.replay import replay_window

D = Decimal
UNIT = 10**30


def window(stop=360000):
    return dict(id="w", account="account", start_ms=0, end_ms=stop)


def source(identity, pre, post, time=1000, block=1, slot="BTC-long", asset="BTC", side=1,
           tx=None, log=None, kind=None):
    delta = abs(post-pre)
    return dict(window_id="w", account="account", source_id=identity, payload_sha256=identity,
                protocol="v2", asset=asset, side=side, slot=slot, source_time_ms=time,
                block=block, tx_index=tx, log_index=log,
                pre_size_raw=str(pre*UNIT), post_size_raw=str(post*UNIT), delta_size_raw=str(delta*UNIT),
                kind=kind or ("increase" if post>pre else "decrease" if post<pre else "context"),
                full_close=bool(pre>0 and post==0), valid=True, issue=None)


def market(stop=600000, funding=(), opens=None, closes=None):
    opens, closes = opens or {}, closes or {}
    candles = {a:{} for a in ("BTC", "ETH")}
    for asset, price in (("BTC", "100"), ("ETH", "50")):
        for t in range(-60000, stop+60000, 60000):
            candles[asset][t] = dict(open=D(opens.get((asset,t), price)), close=D(closes.get((asset,t), price)),
                completed_at_ms=t+60000, source_id=f"{asset}:{t}")
    return Market(candles, list(funding))


def funding(asset, t, rate, identity=None):
    return dict(asset=asset, time_ms=t, rate=rate, source_id=identity or f"{asset}:{t}")


def replay(rows, *, candles=None, capital="1000", initial=".1", stop=360000, anchors=()):
    w=window(stop)
    normalized, instructions, segments, complications = normalize(rows, list(anchors), [w])
    result = replay_window(w, segments[0], instructions, candles or market(), capital, "test",
                           dict(initial=initial, maintenance=".005"))
    return result, (normalized, instructions, segments, complications)


class SourceOrderTests(unittest.TestCase):
    def test_native_order_uses_transaction_and_log_indices(self):
        a=source("hash-z",0,100,tx=1,log=9)
        b=source("hash-a",100,50,tx=2,log=1)
        ordered, basis=resolve_block([b,a], {a["slot"]:0})
        self.assertEqual([r["source_id"] for r in ordered], ["hash-z","hash-a"])
        self.assertEqual(basis,"native_transaction_log_order")

    def test_indexed_order_uniquely_supported_by_source_states(self):
        a=source("last-lexically",0,100)
        b=source("first-lexically",100,50)
        ordered,basis=resolve_block([b,a], {a["slot"]:0})
        self.assertEqual([r["source_id"] for r in ordered], [a["source_id"],b["source_id"]])
        self.assertEqual(basis,"derived_unique_size_transition_order")

    def test_competing_independent_legs_censor_before_block_and_no_resume(self):
        rows=[source("known",0,100),source("btc",100,200,time=61000,block=2),
              source("eth",0,100,time=61000,block=2,asset="ETH",slot="ETH-long"),
              source("later",200,0,time=121000,block=3)]
        original=deepcopy(rows)
        source_rows,instructions,segments,issues=normalize(rows,[],[window()])
        self.assertEqual(rows,original)
        self.assertEqual(segments[0]["effective_end_ms"],61000)
        self.assertEqual(segments[0]["censor_reasons"],["ambiguous_consequential_order"])
        self.assertEqual([r["source_id"] for r in instructions],["known"])
        self.assertTrue(instructions[0]["fill_eligible"])
        self.assertEqual(source_rows[-1]["exclusion_reason"],"after_segment_censor")

    def test_unique_per_position_chains_do_not_establish_account_wide_order(self):
        # Two internally unique chains have six interleavings. Their final source
        # sizes agree, but the account before the first BTC/ETH request differs.
        btc=[source("btc1",0,100),source("btc2",100,200)]
        eth=[source("eth1",0,100,asset="ETH",slot="ETH-long"),
             source("eth2",100,200,asset="ETH",slot="ETH-long")]
        self.assertIsNotNone(resolve_block(btc,{"BTC-long":0})[0])
        self.assertIsNotNone(resolve_block(eth,{"ETH-long":0})[0])
        ordered,reason=resolve_block(btc+eth,{"BTC-long":0,"ETH-long":0})
        self.assertIsNone(ordered)
        self.assertEqual(reason,"ambiguous_consequential_order")
        result,parts=replay(btc+eth)
        self.assertEqual(parts[2][0]["effective_end_ms"],1000)
        self.assertEqual(result["fills"],[])

    def test_arrival_before_censor_with_later_fill_is_not_executed(self):
        rows=[source("arrives",0,100,time=1000),source("btc",100,200,time=2000,block=2),
              source("eth",0,100,time=2000,block=2,asset="ETH",slot="ETH-long")]
        result,parts=replay(rows)
        self.assertFalse(parts[1][0]["fill_eligible"])
        self.assertEqual(result["fills"],[])
        self.assertEqual(result["summary"]["cash"],D(1000))

    def test_invalid_anchor_not_admitted_or_counted_as_carry_in(self):
        a=dict(window_id="w",slot="BTC-long",size_raw=str(999*UNIT),valid=False,
               status="invalid_prior_state")
        _,ins,segs,_=normalize([source("open",0,100)],[a],[window()])
        self.assertEqual(segs[0]["source_carry_in_slots"],0)
        self.assertEqual(segs[0]["censor_reasons"],[])
        self.assertEqual(len(ins),1)

    def test_real_v2_unavailable_anchor_shape_does_not_invent_carry(self):
        a=dict(window_id="w",slot="BTC-long",size_raw=None,valid=False,
               status="ambiguous_latest_prior_block",raw_evidence_json="[]")
        _,ins,segs,_=normalize([source("open",0,100)],[a],[window()])
        self.assertEqual(segs[0]["source_carry_in_slots"],0)
        self.assertEqual(len(ins),1)

    def test_duplicate_native_coordinates_do_not_create_a_sequence(self):
        a=source("a",0,100,tx=1,log=1)
        b=source("b",0,100,tx=1,log=1,asset="ETH",slot="ETH-long")
        ordered,reason=resolve_block([b,a],{})
        self.assertIsNone(ordered)

    def test_duplicate_native_coordinates_rejected_in_mixed_indexed_group(self):
        a=source("a",0,100,tx=1,log=1)
        middle=source("indexed-context",100,100)
        b=source("b",100,200,tx=1,log=1)
        ordered,reason=resolve_block([b,middle,a], {a['slot']:0})
        self.assertIsNone(ordered, 'A unique size path cannot repair contradictory native coordinates')

    def test_one_block_with_conflicting_timestamps_is_not_two_ordered_groups(self):
        rows=[source("a",0,100,time=1000,block=1),
              source("b",100,200,time=2000,block=1)]
        _,ins,segs,_=normalize(rows,[],[window()])
        self.assertEqual(segs[0]["effective_end_ms"],1000)
        self.assertEqual(ins,[])


class ReplayClockTests(unittest.TestCase):
    def test_strict_next_minute_completed_context_and_exclusive_end(self):
        m=market(opens={("BTC",60000):"111",("BTC",120000):"123"},
                 closes={("BTC",0):"109",("BTC",60000):"117",("BTC",120000):"999999"})
        rows=[source("before",0,100,time=59999),source("at",100,200,time=60000,block=2),
              source("end",200,0,time=179999,block=3)]
        r,parts=replay(rows,candles=m,stop=180000)
        self.assertEqual([x["time_ms"] for x in r["fills"]],[60000,120000])
        self.assertEqual([x["fill_price"] for x in r["fills"]],[D(111),D(123)])
        self.assertEqual([x["trailing_close"] for x in r["fills"]],[D(109),D(117)])
        self.assertEqual([x["latest_completed_at_ms"] for x in r["fills"]],[60000,120000])
        self.assertFalse(parts[1][-1]["fill_eligible"])

    def test_boundary_settlement_before_close_offset_after_new_fill(self):
        rows=[source("open",0,100,time=1000),source("close",100,0,time=61000,block=2),
              source("reopen",0,100,time=121000,block=3)]
        m=market(funding=[funding("BTC",60000,".01"),funding("BTC",60005,".01"),
                          funding("BTC",120000,".01"),funding("BTC",120005,".01"),
                          funding("BTC",180005,".01")])
        result,_=replay(rows,candles=m,stop=240000)
        postings=[r for r in result["journal"] if r["event_type"]=="funding"]
        self.assertEqual([r["time_ms"] for r in postings],[60005,120000,180005])
        self.assertEqual([r["funding_delta"] for r in postings],[D(-1)]*3)
        boundary=[r["event_type"] for r in result["journal"] if r["time_ms"]==120000]
        self.assertEqual(boundary,["funding","instruction"])
        self.assertEqual(result["summary"]["funding"],D(-3))

    def test_funding_uses_completed_close_then_immediate_old_mark_maintenance(self):
        rows=[source("open",0,100)]
        m=market(funding=[funding("BTC",60005,".105")],
                 opens={("BTC",120000):"1000000"},closes={("BTC",0):"100",("BTC",60000):"1000000"})
        r,_=replay(rows,candles=m,capital="11",stop=180000)
        forced=[x for x in r["journal"] if x["event_type"]=="forced_exit"]
        self.assertEqual(len(forced),1)
        self.assertEqual(forced[0]["time_ms"],60005)
        self.assertEqual(forced[0]["valuation_time_ms"],60000)
        self.assertEqual(forced[0]["fill_price"],D(100))
        self.assertEqual(r["summary"]["cash"],D('.4'))

    def test_same_timestamp_funding_batch_cannot_transiently_liquidate(self):
        rows=[source("btc",0,100,time=1000),source("eth",0,100,time=2000,block=2,
              asset="ETH",slot="ETH-short",side=-1)]
        snapshots=[]
        for reverse in (False,True):
            events=[funding("BTC",60005,".02"),funding("ETH",60005,".02")]
            m=market(funding=events[::-1] if reverse else events)
            r,_=replay(rows,candles=m,capital="2.1",initial=".01",stop=180000)
            self.assertEqual(r["summary"]["forced_exits"],0)
            self.assertEqual(r["summary"]["funding"],D(0))
            self.assertEqual(r["summary"]["cash"],D(2))
            self.assertEqual(r["summary"]["max_drawdown"],D('.1'))
            snapshots.append({k:v for k,v in r["summary"].items() if k!="elapsed_seconds"})
        self.assertEqual(snapshots[0],snapshots[1])

    def test_open_holdings_mark_every_minute_even_without_external_events(self):
        m=market(opens={("BTC",120000):"80"})
        r,_=replay([source("open",0,90)],candles=m,capital="10",stop=300000)
        forced=[x for x in r["journal"] if x["event_type"]=="forced_exit"]
        self.assertEqual([x["time_ms"] for x in forced],[120000])
        self.assertEqual(r["summary"]["cash"],D('-8.081'))
        self.assertTrue(r["summary"]["exhausted"])

    def test_asset_marks_update_atomically_at_boundary(self):
        rows=[source("btc",0,100),source("eth",0,100,time=2000,block=2,
              slot="ETH-long",asset="ETH")]
        m=market(opens={("BTC",120000):"50",("ETH",120000):"75"})
        r,_=replay(rows,candles=m,capital="21",stop=180000)
        self.assertEqual(r["summary"]["forced_exits"],0)
        at_boundary=next(x for x in r["accounts"] if x["time_ms"]==120000)
        self.assertEqual(at_boundary["unrealised"],D(0))
        self.assertEqual(at_boundary["gross"],D(200))

    def test_rejection_does_not_change_source_fraction_or_history(self):
        rows=[source("big",0,1000),source("reduce",1000,500,time=61000,block=2),
              source("small",500,550,time=121000,block=3),source("close",550,0,time=181000,block=4)]
        original=deepcopy(rows)
        small,small_parts=replay(rows,capital="10",stop=300000)
        large,large_parts=replay(rows,capital="1000",stop=300000)
        self.assertEqual(rows,original)
        self.assertEqual(small_parts,large_parts)
        events=[x for x in small["journal"] if x["event_type"]=="instruction"]
        self.assertEqual([x["status"] for x in events],["rejected","noop","accepted","filled"])
        self.assertEqual(events[1]["source_fraction"],D('.5'))
        self.assertEqual(small["summary"]["gross"],D(0))
        self.assertEqual(small["summary"]["commission"],D('.05'))

    def test_future_perturbations_cannot_change_earlier_replay_prefix(self):
        rows=[source("open",0,100),source("add",100,200,time=61000,block=2),
              source("later",200,100,time=181000,block=3)]
        m=market(funding=[funding("BTC",180005,".01")])
        changed=deepcopy(m)
        # At120000, minute120000 has only opened: its HLC/volume are unavailable.
        for a in ('BTC','ETH'):
            for t,c in changed.candles[a].items():
                c.update(high=D('999999'),low=D('.001'),volume=D('999999999'))
                if t>=120000:c['close']=D('999999')
                if t>120000:c['open']=D('777777')
        changed.funding[0]['rate']='-.8'
        altered_rows=deepcopy(rows)
        altered_rows[-1].update(source_pnl='999999',source_collateral='999999')
        a,_=replay(rows,candles=m)
        b,_=replay(altered_rows,candles=changed)
        for key in ('journal','fills','accounts'):
            self.assertEqual([x for x in a[key] if x['time_ms']<=120000],
                             [x for x in b[key] if x['time_ms']<=120000])
        self.assertNotEqual(a['summary']['cash'],b['summary']['cash'])

    def test_completed_candle_guard_rejects_future_publication(self):
        m=market()
        m.candles['BTC'][0]['completed_at_ms']=60001
        with self.assertRaisesRegex(ValueError,'Future candle'):
            replay([source('open',0,100)],candles=m)


if __name__ == '__main__':
    unittest.main()
