"""The fixtures are synthetic native events, not claimed live transactions."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot import source_v1 as m

ACCOUNT = '0x' + '1' * 40
VAULT = '0x' + '2' * 40
KEY = '0x' + '3' * 64
TOKEN = '0x' + '4' * 40
UNIT = 10 ** 30


def event(name, block, index, *, size=None, delta=None, collateral=None,
          addition=None, fee=0, key=KEY, asset='BTC', long=True, timestamp=None):
    tx = '0x' + format(block, '064x')
    values = {'contract': VAULT, 'fee': str(fee * UNIT),
              'averagePrice': str(20000 * UNIT), 'entryFundingRate': '123'}
    row = {'source_identity': f'42161:{tx}:{index}',
           'source_namespace': 'chain:42161:native-log', 'event_name': name,
           'account': ACCOUNT, 'asset': asset, 'is_long': long,
           'position_key': key, 'collateral_token': TOKEN,
           'block_number': block, 'block_hash': '0x' + format(block + 1000, '064x'),
           'transaction_hash': tx, 'transaction_index': 0, 'log_index': index,
           'timestamp_seconds': timestamp if timestamp is not None else 100 + block,
           'source_size_usd_raw': str(size * UNIT) if size is not None else None,
           'size_delta_usd_raw': str(delta * UNIT) if delta is not None else None,
           'collateral_amount_raw': str(collateral * UNIT) if collateral is not None else None,
           'collateral_delta_raw': str(addition * UNIT) if addition is not None else None,
           'source_values_json': json.dumps(values), 'source_part': 'retained/native.parquet',
           'source_part_sha256': 'a' * 64, 'source_raw_ref': 'raw/native.json.gz',
           'source_raw_sha256': 'b' * 64, 'source_row_index': index, 'value_versions': 1}
    row['payload_sha256'] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    return row


def pair(name, block, size, delta, collateral, *, close=False, **kwargs):
    return [event(name, block, 4, delta=delta, **kwargs),
            event('ClosePosition' if close else 'UpdatePosition', block, 5,
                  size=size, collateral=collateral, **{k: v for k, v in kwargs.items()
                                                    if k in ('key', 'asset', 'long')})]


class V1PilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'dataset'
        self.root.mkdir()
        self.serial = 0

    def run_rows(self, rows, windows=None):
        self.serial += 1
        path = self.root / f'part{self.serial}.parquet'
        pq.write_table(pa.Table.from_pylist(rows), path, compression='zstd')
        manifest = {'files': [{'protocol': 'v1', 'table': 'vault_events',
                              'path': path.name, 'rows': len(rows), 'sha256': m._sha(path)}]}
        windows = windows or [{'id': 'test', 'account': ACCOUNT, 'start_ms': 100000, 'end_ms': 200000}]
        out = self.base / f'out{self.serial}'
        result = m.extract(self.root, manifest, windows, out)
        self.assertEqual(pq.read_table(out / 'v1/records.parquet').num_rows, len(result['records']))
        return result

    def test_open_add_partial_close_reopen_liquidation_and_collateral_only(self):
        rows = pair('IncreasePosition', 1, 100, 100, 19, addition=20, fee=1)
        rows += pair('IncreasePosition', 2, 150, 50, 28, addition=10, fee=1)
        rows += pair('DecreasePosition', 3, 90, 60, 18, addition=10, fee=1)
        rows += pair('IncreasePosition', 4, 90, 0, 23, addition=5)
        rows += pair('DecreasePosition', 5, 90, 90, 0, close=True)
        rows += pair('IncreasePosition', 6, 200, 200, 9, addition=10, fee=1)
        rows += [event('LiquidatePosition', 7, 3, size=200, collateral=9),
                 event('CollectMarginFees', 3, 1, fee=1)]
        result = self.run_rows(rows)
        records = result['records']
        self.assertEqual(len(records), 7)
        self.assertTrue(all(x['valid'] for x in records))
        self.assertEqual([int(x['pre_size_raw']) // UNIT for x in records], [0, 100, 150, 90, 90, 0, 200])
        self.assertEqual([int(x['post_size_raw']) // UNIT for x in records], [100, 150, 90, 90, 0, 200, 0])
        self.assertEqual(records[3]['kind'], 'context')
        self.assertEqual(records[4]['source_post_collateral_raw'], '0')
        self.assertEqual(records[4]['source_pre_collateral_raw'], str(23 * UNIT))
        self.assertIsNone(records[4]['source_ratio'])
        self.assertEqual(records[5]['source_pre_collateral_raw'], '0')
        self.assertEqual(records[6]['kind'], 'source_liquidation')
        self.assertEqual(records[6]['delta_size_raw'], str(200 * UNIT))
        self.assertEqual(records[0]['gross_input_usd'], '20')
        support = json.loads(records[2]['raw_evidence_json'])
        self.assertEqual(len(support['fee_context_same_transaction']), 1)
        self.assertEqual(support['state']['source_raw_sha256'], 'b' * 64)

    def test_carry_in_anchors_all_slots_and_exact_ratio(self):
        eth_key = '0x' + '5' * 64
        rows = [event('UpdatePosition', 1, 5, size=100, collateral=20),
                event('UpdatePosition', 2, 5, size=300, collateral=50, key=eth_key, asset='ETH', long=False)]
        rows += pair('DecreasePosition', 4, 60, 40, 12)
        windows = [{'id': 'carry', 'account': ACCOUNT, 'start_ms': 103000, 'end_ms': 110000}]
        result = self.run_rows(rows, windows)
        self.assertEqual(len(result['anchors']), 2)
        self.assertEqual(result['records'][0]['source_pre_collateral_raw'], str(20 * UNIT))
        self.assertEqual(result['records'][0]['source_ratio'], '5')
        self.assertTrue(result['diagnostics'][-1]['source_account_flatness'].startswith('unknown'))

    def test_missing_pair_and_orphan_do_not_hide_other_account_window(self):
        rows = [event('IncreasePosition', 1, 4, delta=100),
                event('UpdatePosition', 2, 5, size=300, collateral=20)]
        rows += pair('IncreasePosition', 10, 20, 20, 4, addition=4)
        windows = [{'id': 'bad', 'account': ACCOUNT, 'start_ms': 100000, 'end_ms': 105000},
                   {'id': 'good', 'account': ACCOUNT, 'start_ms': 109000, 'end_ms': 112000}]
        # The earlier orphan is real carry-in evidence for the same key. Use a
        # different slot in the good window to avoid hiding that discontinuity.
        for row in rows[-2:]: row['position_key'] = '0x' + '6' * 64
        result = self.run_rows(rows, windows)
        bad = [r for r in result['records'] if r['window_id'] == 'bad']
        good = [r for r in result['records'] if r['window_id'] == 'good']
        self.assertEqual(len(bad), 2)
        self.assertTrue(all(not r['valid'] for r in bad))
        self.assertTrue(good[0]['valid'])
        self.assertFalse(bad[1]['is_primary_source_action'])

    def test_mismatched_size_continuity_is_explicit_not_reset(self):
        rows = [event('UpdatePosition', 1, 5, size=100, collateral=20)]
        rows += pair('DecreasePosition', 4, 80, 40, 12)
        result = self.run_rows(rows, [{'id': 'test', 'account': ACCOUNT, 'start_ms': 103000, 'end_ms': 110000}])
        self.assertFalse(result['records'][0]['valid'])
        self.assertEqual(result['records'][0]['issue'], 'size_continuity_disagrees_with_previous_state')

    def test_duplicate_identity_dedups_but_conflicting_payload_is_invalid(self):
        rows = pair('IncreasePosition', 1, 100, 100, 20, addition=20)
        result = self.run_rows(rows + [dict(rows[0])])
        self.assertEqual(len(result['records']), 1)
        self.assertTrue(result['records'][0]['valid'])
        changed = {**rows[0], 'payload_sha256': 'c' * 64, 'size_delta_usd_raw': str(90 * UNIT)}
        result = self.run_rows(rows + [changed])
        self.assertFalse(result['records'][0]['valid'])
        self.assertEqual(result['records'][0]['issue'], 'conflicting_primary_payload_versions')
        self.assertEqual(len(json.loads(result['records'][0]['raw_evidence_json'])['conflicting_or_duplicate_versions']), 2)

    def test_wrong_native_pair_or_missing_time_is_invalid(self):
        rows = pair('IncreasePosition', 1, 100, 100, 20, addition=20)
        rows[1]['block_hash'] = '0x' + 'f' * 64
        result = self.run_rows(rows)
        self.assertEqual(result['records'][0]['issue'], 'state_pair_native_identity_or_time_mismatch')
        rows = pair('IncreasePosition', 2, 100, 100, 20, addition=20)
        rows[0]['timestamp_seconds'] = None
        result = self.run_rows(rows)
        self.assertFalse(result['records'][0]['valid'])
        self.assertIsNone(result['records'][0]['source_time_ms'])

    def test_primary_bound_includes_zero_delta_context(self):
        rows = pair('IncreasePosition', 1, 100, 100, 20, addition=20)
        rows += pair('IncreasePosition', 2, 100, 0, 25, addition=5)
        with patch.object(m, 'MAX_PRIMARY_PER_WINDOW', 1):
            with self.assertRaisesRegex(ValueError, 'primary action cap'): self.run_rows(rows)

    def test_forbid_dataset_output_and_mutated_manifest_input(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            m.extract(self.root, {'files': []}, [], self.root / 'output')
        path = self.root / 'part.parquet'
        pq.write_table(pa.Table.from_pylist(pair('IncreasePosition', 1, 100, 100, 20)), path)
        manifest = {'files': [{'protocol': 'v1', 'table': 'vault_events', 'path': path.name,
                              'rows': 2, 'sha256': '0' * 64}]}
        with self.assertRaisesRegex(ValueError, 'hash/row count'):
            m.extract(self.root, manifest, [], self.base / 'out')


if __name__ == '__main__': unittest.main()
