"""Actual-timestamp funding statistics, with no invented publication/rate data."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.market_feature_specs import FEATURES
from gmx_pilot.market_funding_features import FundingHistory, DAY, HOUR

DEFINITIONS=[d for d in FEATURES if d['cadence']=='funding']


class FundingFeatureTests(unittest.TestCase):
    def history(self,rows,coverage=None):
        return FundingHistory(rows,coverage=coverage or [dict(start_ms=0,end_ms=100*DAY)],store_end_ms=100*DAY-1)

    def test_statistics_use_actual_events_and_population_denominator(self):
        rows=[dict(end_ms=i*DAY+5,last_settled_funding_rate=(i%3-1)/1000,interval_hours=24.) for i in range(41)]
        history=self.history(rows)
        at=40*DAY+6
        observed=history.at(at,DEFINITIONS)
        rates=[r['last_settled_funding_rate'] for r in rows if at-30*DAY<r['end_ms']<=at]
        mean=math.fsum(rates)/len(rates)
        self.assertAlmostEqual(observed['settled_funding_mean_30d'],mean)
        self.assertAlmostEqual(observed['settled_funding_std_30d'],math.sqrt(math.fsum((r-mean)**2 for r in rates)/len(rates)))
        self.assertAlmostEqual(observed['settled_funding_positive_share_30d'],sum(r>0 for r in rates)/len(rates))
        self.assertAlmostEqual(observed['settled_funding_deviation_30d'],rows[-1]['last_settled_funding_rate']-mean)
        self.assertEqual(observed['window_context'][str(30*DAY)]['settlement_events'],30)
        self.assertEqual(observed['latest_settlement_ms'],40*DAY+5)

    def test_future_changed_or_appended_rates_do_not_change_current_statistics(self):
        rows=[dict(settlement_time_ms=i*8*HOUR+5,funding_rate_raw=str(i/10000),funding_interval_hours_raw='8') for i in range(100)]
        cutoff=30*DAY+6
        prefix=[r for r in rows if r['settlement_time_ms']<=cutoff]
        mutated=[dict(r,funding_rate_raw='999') if r['settlement_time_ms']>cutoff else r for r in rows]
        self.assertEqual(self.history(prefix).at(cutoff,DEFINITIONS),self.history(mutated).at(cutoff,DEFINITIONS))

    def test_long_window_gap_does_not_destroy_recent_window_or_last_fact(self):
        rows=[dict(end_ms=i*DAY+5,last_settled_funding_rate=.001) for i in range(41)]
        observed=self.history(rows,coverage=[dict(start_ms=0,end_ms=15*DAY),dict(start_ms=16*DAY,end_ms=100*DAY)]).at(40*DAY+6,DEFINITIONS)
        self.assertEqual(observed['last_settled_funding_rate'],.001)
        self.assertAlmostEqual(observed['settled_funding_sum_7d'],.007)
        self.assertIsNone(observed['settled_funding_sum_30d'])
        self.assertEqual(observed['settled_funding_sum_30d__reason'],'source_gap')
        self.assertIsNone(observed['interval_hours'])
        self.assertEqual(observed['interval_hours__reason'],'missing_source_field')

    def test_jitter_strict_window_and_missing_rate_are_not_rounded_or_filled(self):
        rows=[dict(end_ms=at,last_settled_funding_rate=rate,interval_hours=8.)
              for at,rate in [(5,.001),(8*HOUR+16,.002),(16*HOUR+2,None),(24*HOUR+1,.003)]]
        observed=self.history(rows).at(24*HOUR+1,DEFINITIONS)
        self.assertEqual(observed['event_count_24h'],4)
        self.assertEqual(observed['nominal_interval_hours_sum_24h'],32)
        self.assertIsNone(observed['settled_funding_sum_24h'])
        self.assertEqual(observed['settled_funding_sum_24h__reason'],'missing_source_field')
        self.assertEqual(observed['last_settled_funding_rate'],.003)

    def test_known_empty_window_zero_sum_differs_from_undefined_mean(self):
        rows=[dict(end_ms=0,last_settled_funding_rate=.001)]
        observed=self.history(rows).at(40*DAY,DEFINITIONS)
        self.assertEqual(observed['settled_funding_sum_30d'],0)
        self.assertIsNone(observed['settled_funding_mean_30d'])
        self.assertEqual(observed['settled_funding_mean_30d__reason'],'undefined_no_settlements')
        self.assertEqual(observed['last_settled_funding_rate'],.001)


if __name__=='__main__':
    unittest.main()
