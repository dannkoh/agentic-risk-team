"""Consequential market-feature failures using analytically checkable fixtures."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.market_feature_build import build_tables, build_pair, build_funding, build_store, validate_output, sha
from gmx_pilot.market_feature_specs import MINUTE, HOUR, DAY, FEATURES


def candles(minutes, *, start=MINUTE, flat=False):
    prices = [100.0 if flat else 100.0 + i*0.01 for i in range(minutes)]
    return pa.table(dict(end_ms=[start+i*MINUTE for i in range(minutes)], close=prices,
        high=prices if flat else [p+1 for p in prices], low=prices if flat else [p-1 for p in prices],
        quote_volume=[0.0 if flat else 1000.0]*minutes, trade_count=[0 if flat else 10]*minutes,
        taker_buy_quote_volume=[0.0 if flat else 600.0]*minutes))


def replace_row(table, index, **changes):
    rows = table.to_pylist()
    rows[index].update(changes)
    return pa.Table.from_pylist(rows, schema=table.schema)


def run(table, *, end=None, start=MINUTE):
    return build_tables(table, symbol='BTCUSDT', start_ms=start, end_ms=end or table['end_ms'][-1].as_py())


class MarketFeatureBuildTests(unittest.TestCase):
    def test_numerical_minute_variation_and_completed_hour_activity(self):
        source = candles(121)
        built = run(source)
        self.assertEqual(built['hour'].num_rows, 2)  # unfinished third hour excluded
        last = built['minute'].slice(120).to_pylist()[0]
        self.assertAlmostEqual(last['log_return_15m'], math.log(101.2/101.05), places=14)
        expected = math.sqrt(math.fsum(math.log((100+i*.01)/(100+(i-1)*.01))**2 for i in range(61,121)))
        self.assertAlmostEqual(last['realized_variation_1h'], expected, places=14)
        hour = built['hour'].slice(1).to_pylist()[0]
        self.assertEqual(hour['end_ms'], 2*HOUR)
        self.assertEqual(hour['quote_volume_1h'], 60_000)
        self.assertEqual(hour['trade_count_1h'], 600)
        self.assertAlmostEqual(hour['taker_buy_quote_imbalance_1h'], .2)
        self.assertAlmostEqual(hour['log_return_1h'], math.log(101.19/100.59), places=14)

    def test_future_changes_cannot_change_earlier_values(self):
        source = candles(26*60)
        prefix = source.slice(0,25*60)
        modified = replace_row(source, 25*60, close=99999., high=99999., quote_volume=1e10)
        base, extended = run(prefix), run(modified)
        for cadence, table in base.items():
            compared = extended[cadence].slice(0,len(table))
            self.assertEqual(table.to_pylist(), compared.to_pylist(), cadence)
        cutoff = run(modified,end=25*HOUR)
        for cadence in base:
            self.assertEqual(base[cadence].to_pylist(),cutoff[cadence].to_pylist(),cadence)

    def test_missing_minute_stays_on_grid_and_poisoned_windows_recover(self):
        source = candles(240)
        source = pa.concat_tables([source.slice(0,70),source.slice(71)])
        built = run(source)
        rows = built['minute'].to_pylist()
        self.assertEqual(len(rows),240)
        self.assertTrue(rows[70]['source_gap'])
        self.assertIsNone(rows[70]['close_1m'])
        self.assertEqual(rows[85]['log_return_15m__reason'],'source_gap')
        self.assertIsNone(rows[85]['log_return_15m'])
        self.assertIsNotNone(rows[86]['log_return_15m'])
        self.assertEqual(rows[130]['realized_variation_1h__reason'],'source_gap')
        self.assertIsNotNone(rows[131]['realized_variation_1h'])
        hour = built['hour'].to_pylist()
        self.assertTrue(hour[1]['source_gap'])
        self.assertEqual(hour[1]['quote_volume_1h__reason'],'source_gap')
        self.assertIsNone(hour[2]['log_return_1h'])
        self.assertIsNotNone(hour[3]['log_return_1h'])

    def test_missing_activity_does_not_erase_known_prices(self):
        source = replace_row(candles(180),75,quote_volume=None)
        built = run(source)
        row = built['hour'].to_pylist()[1]
        self.assertFalse(row['source_gap'])
        self.assertEqual(row['quote_volume_1h__reason'],'missing_source_field')
        self.assertEqual(row['taker_buy_quote_imbalance_1h__reason'],'missing_source_field')
        self.assertIsNotNone(row['log_return_1h'])
        self.assertIsNotNone(row['trade_count_1h'])

    def test_zero_activity_and_zero_variation_are_not_undefined_ratios(self):
        built = run(candles(8*24*60,flat=True))
        minute, hour = built['minute'].to_pylist()[-1], built['hour'].to_pylist()[-1]
        self.assertEqual(minute['realized_variation_1h'],0)
        self.assertEqual(hour['quote_volume_1h'],0)
        self.assertEqual(hour['trade_count_1h'],0)
        self.assertEqual(hour['realized_variation_24h'],0)
        for name in ('relative_quote_volume_1h','taker_buy_quote_imbalance_1h','range_location_24h','variance_ratio_24h_7d','downside_variation_share_24h'):
            self.assertIsNone(hour[name],name)
            self.assertEqual(hour[name+'__reason'],'undefined_zero_denominator',name)
        pair = build_pair(built['hour'],built['hour']).to_pylist()[-1]
        self.assertIsNone(pair['eth_btc_correlation_7d'])
        self.assertEqual(pair['eth_btc_correlation_7d__reason'],'undefined_zero_variance')

    def test_daily_average_uses_daily_closes_and_full_history(self):
        built = run(candles(50*24*60))
        rows = built['day'].to_pylist()
        self.assertEqual(len(rows),50)
        self.assertTrue(all(row['distance_sma_50d__reason']=='insufficient_history' for row in rows[:-1]))
        closes = [100+(day*1440-1)*.01 for day in range(1,51)]
        expected = closes[-1]/(math.fsum(closes)/50)-1
        self.assertAlmostEqual(rows[-1]['distance_sma_50d'],expected,places=13)
        every_minute_mean = (100+(100+(50*1440-1)*.01))/2
        self.assertNotAlmostEqual(rows[-1]['distance_sma_50d'],closes[-1]/every_minute_mean-1,places=4)

    def test_hourly_trend_lookbacks_and_convergence(self):
        built = run(candles(200*60))
        rows = built['hour'].to_pylist()
        self.assertIsNone(rows[166]['sma_separation_24h_7d'])
        self.assertIsNotNone(rows[167]['sma_separation_24h_7d'])
        self.assertIsNone(rows[167]['log_return_7d'])
        self.assertIsNotNone(rows[168]['log_return_7d'])
        self.assertIsNone(rows[190]['sma_separation_change_24h'])
        self.assertAlmostEqual(rows[191]['sma_separation_change_24h'],rows[191]['sma_separation_24h_7d']-rows[167]['sma_separation_24h_7d'],places=14)
        latest = rows[-1]
        cs = [100+(i*60-1)*.01 for i in range(1,201)]
        self.assertAlmostEqual(latest['sma_separation_24h_7d'],(math.fsum(cs[-24:])/24)/(math.fsum(cs[-168:])/168)-1,places=13)
        high, low = cs[-1]+1, 100+(176*60)*.01-1
        self.assertAlmostEqual(latest['range_location_24h'],(cs[-1]-low)/(high-low),places=13)

    def test_pair_beta_is_directional_and_identical_series_are_correlated(self):
        built = run(candles(200*60))
        eth = built['hour'].to_pylist()
        for row in eth:
            if row['log_return_1h'] is not None:
                row['log_return_1h'] *= 2
            if row['log_return_24h'] is not None:
                row['log_return_24h'] *= 2
        pair = build_pair(built['hour'],pa.Table.from_pylist(eth,schema=built['hour'].schema)).to_pylist()[-1]
        self.assertAlmostEqual(pair['eth_btc_correlation_7d'],1,places=12)
        self.assertAlmostEqual(pair['eth_on_btc_beta_7d'],2,places=12)
        self.assertAlmostEqual(pair['eth_minus_btc_log_return_24h'],eth[-1]['log_return_24h']/2,places=14)

    def test_invalid_values_duplicates_alignment_and_partial_start(self):
        bad = replace_row(candles(180),80,close=-10.)
        minute = run(bad)['minute'].to_pylist()[80]
        self.assertEqual(minute['close_1m__reason'],'invalid_source_value')
        source = candles(61)
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            run(pa.concat_tables([source,source.slice(0,1)]))
        with self.assertRaisesRegex(ValueError,'unaligned'):
            run(replace_row(source,3,end_ms=4*MINUTE+1))
        partial = run(candles(90,start=31*MINUTE),start=31*MINUTE)
        rows = partial['hour'].to_pylist()
        self.assertTrue(rows[0]['source_gap'])
        self.assertEqual(rows[0]['quote_volume_1h__reason'],'insufficient_history')
        self.assertEqual(rows[1]['quote_volume_1h'],60_000)

    def test_pair_before_other_instrument_history_is_insufficient(self):
        hourly=run(candles(200*60))['hour']
        pair=build_pair(hourly,hourly.slice(100)).to_pylist()
        self.assertFalse(pair[50]['source_gap'])
        for name in ('eth_btc_correlation_7d','eth_minus_btc_log_return_24h'):
            self.assertIsNone(pair[50][name])
            self.assertEqual(pair[50][name+'__reason'],'insufficient_history')

    def test_funding_actual_milliseconds_cutoff_and_source_coverage(self):
        times = [5,8*HOUR+16,16*HOUR+2,24*HOUR+1,32*HOUR+5]
        funding = pa.table(dict(settlement_time_ms=times,funding_rate_raw=['.001','.002','-.001','.003','.004'],funding_interval_hours_raw=['8']*5))
        rows = build_funding(funding,symbol='BTCUSDT',end_ms=DAY+1,coverage=[dict(start_ms=0,end_ms=2*DAY)]).to_pylist()
        self.assertEqual([r['end_ms'] for r in rows],times[:4])
        self.assertEqual(rows[-1]['event_count_24h'],4) # five-ms first event remains inside (1ms,24h+1ms]
        self.assertAlmostEqual(rows[-1]['settled_funding_sum_24h'],.005)
        self.assertEqual(rows[-1]['nominal_interval_hours_sum_24h'],32)
        self.assertEqual(rows[0]['settled_funding_sum_24h__reason'],'insufficient_history')
        gap = build_funding(funding,symbol='BTCUSDT',end_ms=2*DAY,coverage=[dict(start_ms=0,end_ms=HOUR),dict(start_ms=8*HOUR,end_ms=2*DAY)]).to_pylist()
        self.assertEqual(gap[3]['settled_funding_sum_24h__reason'],'source_gap')
        self.assertEqual(gap[3]['last_settled_funding_rate'],.003)

    def test_every_null_has_reason_and_finite_values_have_none(self):
        built = run(candles(26*60))
        for cadence, table in built.items():
            names = [item['name'] for item in FEATURES if item['cadence']==cadence]
            for row in table.to_pylist():
                for name in names:
                    self.assertEqual(row[name] is None,row[name+'__reason'] is not None,(name,row['end_ms']))
                    if row[name] is not None:
                        self.assertTrue(math.isfinite(row[name]))

    def test_persistence_validation_rejects_nonfinite_or_mislabeled_values(self):
        table=run(candles(120))['minute']
        for changes in (dict(close_1m=float('nan')),dict(close_1m=None,close_1m__reason=None),dict(close_1m__reason='source_gap')):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                validate_output(replace_row(table,100,**changes),symbol='BTCUSDT',cadence='minute')

    def test_pair_missing_hours_are_not_compressed_and_empty_funding_is_typed(self):
        hourly=run(candles(200*60))['hour']
        missing=pa.concat_tables([hourly.slice(0,180),hourly.slice(181)])
        pair=build_pair(missing,missing).to_pylist()
        self.assertEqual(len(pair),200)
        self.assertTrue(pair[180]['source_gap'])
        self.assertEqual(pair[-1]['eth_btc_correlation_7d__reason'],'source_gap')
        empty=build_funding(pa.table({'settlement_time_ms':pa.array([],type=pa.int64())}),symbol='BTCUSDT',end_ms=DAY)
        self.assertEqual(len(empty),0)
        self.assertEqual(empty.schema.field('last_settled_funding_rate').type,pa.float64())
        self.assertEqual(empty.schema.field('last_settled_funding_rate__reason').type,pa.string())

    def test_funding_request_bounds_are_not_expanded_to_month(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'canonical';output=Path(directory)/'shared';files=[]
            for symbol in ('BTCUSDT','ETHUSDT'):
                for kind,table in (
                    (f'market_data/tables/candles/symbol={symbol}/interval=1m',candles(120).append_column('symbol',pa.array([symbol]*120))),
                    (f'funding_and_fees/funding/tables/symbol={symbol}',pa.table(dict(symbol=[symbol],settlement_time_ms=[5],funding_rate_raw=['.001'],
                      funding_interval_hours_raw=pa.array([None],type=pa.string()),source_url=[f'https://fapi.binance.com/fapi/v1/fundingRate?symbol={symbol}&startTime=0&endTime={HOUR-1}&limit=1000'])))):
                    path=root/f'{kind}/year=1970/month=01/part.parquet';path.parent.mkdir(parents=True)
                    pq.write_table(table,path)
                    files.append(dict(path=str(path.relative_to(root)),sha256=sha(path),bytes=path.stat().st_size))
            path=root/'_control/manifests/binance-files.json';path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(files=files)))
            manifest=build_store(root,output,end_ms=2*HOUR)
            self.assertEqual(manifest['funding_coverage']['BTCUSDT'][0]['end_ms'],HOUR)
            self.assertEqual(manifest['funding_coverage']['BTCUSDT'][0]['start_ms'],5)
            self.assertEqual(manifest['funding_coverage']['BTCUSDT'][0]['basis'],'complete_rest_request_bounds')
            funding=pq.ParquetFile(output/'BTCUSDT/funding.parquet').read().to_pylist()[0]
            self.assertIsNone(funding['interval_hours'])
            self.assertEqual(funding['interval_hours__reason'],'missing_source_field')

    def test_manifest_pins_sources_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'canonical'; output=Path(directory)/'shared'
            files=[]
            for symbol in ('BTCUSDT','ETHUSDT'):
                path=root/f'market_data/tables/candles/symbol={symbol}/interval=1m/year=1970/month=01/part.parquet'
                path.parent.mkdir(parents=True)
                source=candles(120).append_column('symbol',pa.array([symbol]*120))
                pq.write_table(source,path)
                files.append(dict(path=str(path.relative_to(root)),sha256=sha(path),bytes=path.stat().st_size))
            path=root/'_control/manifests/binance-files.json';path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(files=files)))
            manifest=build_store(root,output,end_ms=2*HOUR)
            self.assertEqual(manifest['status'],'complete')
            self.assertEqual(len(manifest['files']),13)
            self.assertEqual(manifest['source_manifest']['sha256'],sha(path))
            for entry in manifest['files']:
                self.assertEqual(entry['sha256'],sha(output/entry['path']))
                self.assertTrue(entry['last_ms'] is None or entry['last_ms']<=2*HOUR)
            with self.assertRaisesRegex(ValueError,'never overwritten'):
                build_store(root,output,end_ms=2*HOUR)


if __name__=='__main__':
    unittest.main()
