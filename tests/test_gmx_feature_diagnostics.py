"""Consequential diagnostics checks: nulls and constants must not look like signal."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))

import pyarrow as pa
import pyarrow.parquet as pq

from gmx_pilot.feature_diagnostics import diagnose_table, epoch, run_shared


class FeatureDiagnosticsTests(unittest.TestCase):
    def test_pairwise_nulls_are_not_zero_imputed_or_dropped_globally(self):
        table = pa.table(dict(a=[1., 2., None, 4.], b=[2., 4., 900., 8.],
                              unavailable=[None, None, None, None]))
        result = diagnose_table(table, list(table.column_names))
        self.assertEqual(result['rows'], 4)
        self.assertEqual(result['incomplete_rows'], 4)
        self.assertEqual(result['unavailable_values'], 5)
        self.assertEqual(result['wholly_unavailable_features'], ['unavailable'])
        self.assertEqual(result['high_correlation_pairs'][0]['paired_rows'], 3)
        self.assertAlmostEqual(result['high_correlation_pairs'][0]['correlation'], 1.)

    def test_constants_and_missing_patterns_are_separate_from_duplicates(self):
        table = pa.table(dict(a=[0., 1., None, 3.], b=[-0., 1., None, 3.],
                              c=[0., 1., 2., 3.], constant=[7., 7., None, 7.]))
        result = diagnose_table(table, list(table.column_names))
        self.assertEqual(result['exactly_duplicated_columns'], [['a', 'b']])
        self.assertEqual(result['constant_features'], ['constant'])
        self.assertTrue(all('constant' not in (p['left'], p['right'])
                            for p in result['high_correlation_pairs']))

    def test_nonfinite_values_are_unavailable_without_hiding_rows(self):
        table = pa.table(dict(a=[1., float('inf'), float('nan'), 3.], b=[4., 5., 6., 7.]))
        result = diagnose_table(table, list(table.column_names))
        self.assertEqual(result['per_feature']['a']['unavailable'], 2)
        self.assertEqual(result['rows'], 4)
        self.assertEqual(result['per_feature']['a']['maximum'], 3.)

    def test_shared_diagnostics_exclude_future_and_keep_undefined_after_warmup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / 'store'
            store.mkdir()
            table = pa.table(dict(symbol=['BTC'] * 4,
                end_ms=[epoch('2021-09-13') + n * 60_000 for n in range(3)] + [epoch('2021-09-21')],
                x=[None, None, 2., 999999.], x__reason=['insufficient_history', 'zero_activity', None, None],
                y=[5., 6., 7., 999999.], y__reason=[None] * 4))
            path = store / 'minute.parquet'
            pq.write_table(table, path)
            manifest = dict(files=[dict(symbol='BTC', cadence='minute', path=path.name,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), bytes=path.stat().st_size)],
                catalogue=dict(features=[dict(name=n, cadence='minute', required_history_ms=60_000)
                                         for n in ('x', 'y')]))
            (store / 'manifest.json').write_text(json.dumps(manifest))
            result = run_shared(store, root / 'output')
            series = result['series'][0]
            self.assertEqual(series['rows'], 3)
            self.assertEqual(series['per_feature']['x']['maximum'], 2.)
            self.assertEqual(series['per_feature']['y']['maximum'], 7.)
            missingness = series['missingness_by_feature']['x']
            self.assertEqual(missingness['overall']['unavailable'], 2)
            self.assertEqual(missingness['after_reported_history_requirement']['rows'], 2)
            self.assertEqual(missingness['after_reported_history_requirement']['unavailable'], 1)
            self.assertEqual(missingness['after_reported_history_requirement']['reasons']['zero_activity'], 1)


if __name__ == '__main__':
    unittest.main()
