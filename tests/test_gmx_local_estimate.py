"""Evidence thresholds prevent tiny-page metadata from becoming a budget forecast."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_estimate as estimate


class EstimateEvidenceTests(unittest.TestCase):
    def sample(self, rows, day, *, entity='tradeActions', asset='BTC', size=500):
        return {'entity': entity, 'year': 2023, 'asset': asset, 'sample_day': day,
                'rows': rows, 'requested_page_size': size,
                'compressed_raw_bytes': 1000 + rows * 500,
                'parquet_bytes': 24000 + rows * 250,
                'response_body_bytes': 100 + rows * 1500,
                'request_fingerprint': entity + day + asset}

    def observation(self, entity='tradeActions'):
        return {'entity': entity, 'year': 2023, 'asset': 'BTC', 'start': 0, 'end': 86400 * 31,
                'indexed_rows': 1000000, 'filter_signature': '{}'}

    def forecast(self, samples, entity='tradeActions'):
        daily = [{'entity': entity, 'asset': 'BTC', 'start': 0, 'end': 86400,
                  'filter_signature': '{}', 'accepted_rows': 3, 'status': 'active',
                  'page_size': 500, 'nonempty_pages': 1}]
        return estimate._forecast(self.observation(entity), daily, samples, {})

    def test_three_records_never_produce_a_budget_base(self):
        result = self.forecast([self.sample(3, '2023-07-13')])
        self.assertEqual(result['remaining_rows'], 999997)
        self.assertIsNone(result['forecast'])
        self.assertEqual(result['forecast_status'], 'insufficient_representative_evidence')
        self.assertGreater(result['sample_rates']['parquet_bytes_per_row']['base'], 8000)
        self.assertFalse(result['minimum_evidence_gate']['supported'])
        self.assertEqual(result['sample_rates_usage'], 'diagnostic_observed_page_overhead_not_a_budget_forecast')

    def test_all_three_minimum_requirements_are_required(self):
        two_short_pages = [self.sample(500, day, size=1000) for day in ('2023-07-13', '2023-08-08')]
        self.assertIsNone(self.forecast(two_short_pages)['forecast'])
        one_day = [self.sample(500, '2023-07-13'), self.sample(500, '2023-07-13')]
        self.assertIsNone(self.forecast(one_day)['forecast'])
        too_few = [self.sample(500, '2023-07-13'), self.sample(3, '2023-08-08')]
        self.assertIsNone(self.forecast(too_few)['forecast'])
        enough = [self.sample(500, '2023-07-13'), self.sample(500, '2023-08-08')]
        self.assertIsNotNone(self.forecast(enough)['forecast']['parquet_bytes']['base'])

    def test_fallback_skips_unsupported_tiny_asset_stratum(self):
        samples = [self.sample(3, '2023-07-13'), self.sample(500, '2023-07-13', asset='ETH'),
                   self.sample(500, '2023-08-08', asset='ETH')]
        result = self.forecast(samples)
        self.assertEqual(result['sample_stratum'], 'entity_all_years_assets')
        self.assertTrue(result['minimum_evidence_gate']['supported'])
        self.assertLess(result['sample_rates']['parquet_bytes_per_row']['base'], 400)

    def test_mixed_entity_total_is_unknown_with_separate_supported_subtotal(self):
        samples = [self.sample(3, '2023-07-13')]
        samples += [self.sample(500, day, entity='positionChanges') for day in ('2023-07-13', '2023-08-08')]
        rows = [self.forecast(samples), self.forecast(samples, 'positionChanges')]
        total = estimate._aggregate(rows, [], 0, 86400 * 31)
        self.assertEqual(total['known_counted_rows_in_fully_contained_strata'], 2000000)
        self.assertIsNone(total['forecast_for_fully_contained_observed_strata']['parquet_bytes']['base'])
        subtotal = total['supported_component_subtotals_not_full_scope']['parquet_bytes']['base']
        self.assertGreater(subtotal['subtotal'], 0)
        self.assertEqual(subtotal['entities'], ['positionChanges'])
        self.assertEqual(subtotal['unsupported_count_strata'], 1)
        self.assertFalse(subtotal['is_full_scope_total'])


if __name__ == '__main__':
    unittest.main()
