import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.monitor_triggers import analyze, CounterState, CANDIDATES, D, HOUR


def point(i,t,e,g=100,**kw):
    return dict(observation_index=i,time_ms=t,equity=str(e),gross=str(g),observation_kind='snapshot',
        event_sequence=None,valuation_time_ms=t,part='fixture',row_index=i,**kw)


def summary(end,**kw):
    return dict(window_id='fixture',account='0xfixture',scenario_id='A_1000',regime='A',capital='1000',
        censored=False,start_ms=0,end_ms=end,peak_gross='100',**kw)


def p(t,dd,g=100):
    return dict(time_ms=t,_dd=D(dd),_gross=D(g),equity=str(1000*(1-D(dd))),gross=str(g),
        running_peak='1000',observation_kind='fixture',valuation_time_ms=t,observation_index=t)


class TriggerTests(unittest.TestCase):
    def state(self,skip=False):return CounterState(CANDIDATES[2],skip)

    def test_entry_unchanged_step_and_hysteresis(self):
        s=self.state()
        for t,dd in enumerate(['0','.08','.08','.085','.09','.083','.089','.10','.06','.08']):s.observe(p(t,dd))
        self.assertEqual(list(s.calls),[1,4,7,9]);self.assertEqual(s.recoveries,1)
        self.assertEqual(s.calls[4]['reasons'],{'deterioration'})

    def test_schedule_acknowledges_without_lowering_worst_severity(self):
        s=self.state();s.observe(p(0,'.08'));s.observe(p(1,'.095'),scheduled=True)
        s.observe(p(2,'.082'),scheduled=True);s.observe(p(3,'.096'));s.observe(p(4,'.105'))
        self.assertEqual(s.ack,D('.105'));self.assertNotIn(3,s.calls)
        self.assertEqual(s.calls[1]['reasons'],{'scheduled','deterioration'})
        self.assertEqual(s.calls[2]['reasons'],{'scheduled'})

    def test_same_time_combines_native_reasons_and_final_state(self):
        s=self.state();s.observe(p(1,'.08'));s.observe(p(1,'.095'),scheduled=True);s.observe(p(1,'.07'))
        self.assertEqual(len(s.calls),1);self.assertEqual(s.calls[1]['reasons'],{'scheduled','entry','deterioration'})
        self.assertEqual(D(s.calls[1]['drawdown_fraction']),D('.07'))
        self.assertEqual(D(s.calls[1]['max_review_timestamp_drawdown']),D('.095'))

    def test_zero_lead_is_not_earlier_warning(self):
        s=self.state();s.observe(p(0,'0'));s.observe(p(1,'.08'));s.observe(p(1,'.11'))
        s.observe(p(2,'.09'));s.observe(p(3,'.12'))
        self.assertIsNone(s.crossings[0]['lead_ms']);self.assertEqual(s.crossings[1]['lead_ms'],2)
        m,c,b=s.result(summary(4),dict(active_ms=4))
        self.assertEqual(m['crossings_without_prior_warning'],1);self.assertTrue(b[0]['same_timestamp_warning'])

    def test_recovery_invalidates_old_warning_for_new_jump(self):
        s=self.state();s.observe(p(0,'.08'));s.observe(p(1,'.06'));s.observe(p(2,'.12'))
        self.assertIsNone(s.crossings[0]['prior_warning_ms']);self.assertEqual(s.recoveries,1)

    def test_skip_flat_does_not_reset_peak_or_repeat_concern(self):
        s=self.state(True);s.observe(p(0,'.08'));s.observe(p(1,'.08',0),scheduled=True)
        s.observe(p(2,'.08',100));self.assertEqual(len(s.calls),1);self.assertEqual(s.skipped_flat_schedules,1)
        s.observe(p(3,'.095'));self.assertEqual(s.calls[3]['reasons'],{'deterioration'})

    def test_keep_flat_clock_starts_strictly_after_episode_start(self):
        path=[point(0,0,1000,0),point(1,6*HOUR-1,1000,0)]
        r,_=analyze(path,summary(6*HOUR))
        keep=r[0];skip=r[1]
        self.assertEqual([c['time_ms'] for c in keep[1]],[2*HOUR,4*HOUR]);self.assertEqual(skip[0]['reviews'],0)
        self.assertEqual(skip[0]['active_ms'],0);self.assertIsNone(skip[0]['reviews_per_active_account_day'])

    def test_no_active_gap_interpolation(self):
        with self.assertRaisesRegex(ValueError,'active observation gap'):
            analyze([point(0,0,1000),point(1,3*HOUR,1000)],summary(3*HOUR+1))

    def test_atomic_intermediates_omitted_and_negative_equity_retained(self):
        path=[point(0,0,1000),point(1,60000,2000,atomic_funding_intermediate=True),point(2,60000,1000),point(3,120000,-100)]
        r,_=analyze(path,summary(120001));m,c,b=r[4]
        self.assertEqual(m['atomic_intermediates_excluded'],1);self.assertEqual(len(c),1)
        self.assertEqual(D(c[0]['running_peak']),1000);self.assertEqual(D(c[0]['drawdown_fraction']),D('1.1'))
        self.assertEqual(D(c[0]['signed_room']),-1000)

    def test_prior_warning_requires_warning_region_at_scheduled_review(self):
        s=CounterState(CANDIDATES[0],False)
        s.observe(p(0,'.02'),scheduled=True);s.observe(p(1,'.11'))
        self.assertIsNone(s.crossings[0]['prior_warning_ms'])
        s.observe(p(2,'.09'),scheduled=True);s.observe(p(3,'.12'))
        self.assertEqual(s.crossings[1]['lead_ms'],1)

    def test_scheduled_observation_at_native_time_uses_final_native_state(self):
        # Flat gap until first source opening; same-time price/action order remains native.
        path=[point(0,0,1000,0),point(1,2*HOUR,920),point(2,2*HOUR,900),point(3,2*HOUR+60000,900)]
        r,_=analyze(path,summary(2*HOUR+60001))
        m,c,b=r[4];self.assertEqual(c[0]['reasons'],'deterioration|entry|scheduled')
        self.assertEqual(D(c[0]['equity']),900);self.assertEqual(m['overlaps'],1)
        self.assertEqual(m['active_ms'],60001)

if __name__=='__main__':unittest.main()
