import unittest
from decimal import Decimal as D

from gmx_pilot.drawdown_figures import thin_path, validate_path, select_examples


class DrawdownFigureChecks(unittest.TestCase):
    def test_thinning_keeps_tied_breach_and_return_native_order(self):
        rows = []
        for i in range(100):
            equity = D('100')
            if i == 49:
                equity = D('89')
            rows.append(dict(time_ms=i//2, observation_index=i, equity=str(equity),
                             running_peak='100', drawdown=str((100-equity)/100)))
        out = thin_path(rows, bins=3)
        indices = [x['observation_index'] for x in out]
        self.assertEqual(indices, sorted(indices))
        self.assertIn(48, indices)
        self.assertIn(49, indices)
        self.assertIn(50, indices)
        self.assertEqual([x['equity'] for x in out if x['time_ms'] == 24], ['100', '89'])

    def test_figures_preserve_negative_equity_beyond_one_hundred_percent(self):
        rows = [dict(time_ms=0, equity='100', running_peak='100', drawdown='0'),
                dict(time_ms=1, equity='-10', running_peak='100', drawdown='1.1')]
        validate_path(rows)
        self.assertEqual(thin_path(rows), rows)

    def test_inconsistent_or_decreasing_supplied_peak_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_path([dict(time_ms=1, equity='90', running_peak='100', drawdown='.1'),
                           dict(time_ms=2, equity='90', running_peak='90', drawdown='0')])
        with self.assertRaises(ValueError):
            validate_path([dict(time_ms=1, equity='90', running_peak='100', drawdown='.2')])


class IllustrationSelectionChecks(unittest.TestCase):
    def row(self, name, dd, returned=False, first='.11', active=100, scenario='A_10000'):
        return dict(window_id=name, scenario_id=scenario, capital='10000', allowance='.10',
                    censored=False, no_exposure=False, strict_breach=D(dd)>D('.10'),
                    returned_within_allowance=returned, max_drawdown_fraction=dd,
                    first_breach_equity=str(100*(1-D(first))), first_breach_peak='100',
                    first_breach_observation_index=1, max_drawdown_observation_index=10,
                    active_minutes=active)

    def test_same_preferred_scenario_and_distinct_histories(self):
        rows = [self.row('recover','.15',True), self.row('deep','.6'), self.row('safe','.05')]
        rows += [self.row('other_recover','.14',True,scenario='B_10000'),
                 self.row('other_deep','.7',scenario='B_10000'),
                 self.row('other_safe','.04',scenario='B_10000')]
        chosen, rule = select_examples(list(reversed(rows)))
        self.assertTrue(rule['same_scenario'])
        self.assertEqual({r['scenario_id'] for r in chosen.values()}, {'A_10000'})
        self.assertEqual({r['window_id'] for r in chosen.values()}, {'recover','deep','safe'})

    def test_first_gap_beyond_thirty_percent_is_not_subsequently_deeper(self):
        rows = [self.row('recover','.15',True), self.row('gap','.4',first='.39'), self.row('safe','.05')]
        chosen, rule = select_examples(rows)
        self.assertNotIn('deeper_decline', chosen)
        self.assertIn('deeper_decline', rule['missing'])


if __name__ == '__main__':
    unittest.main()
