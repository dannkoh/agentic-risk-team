"""Native RPC hex fields must serialize without losing price precision or time status."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_oracles as oracle
from gmx_local_store import parquet_bytes

TOKEN = '0x82af49447d8a07e3bd95bd0d56f35241523fbab1'


@unittest.skipUnless(importlib.util.find_spec('pyarrow'), 'PyArrow required for serialization test')
class OracleSerializationTests(unittest.TestCase):
    def test_native_hex_fields_and_uint_prices_round_trip(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        log = {'id': 'native-example', 'address': oracle.EMITTER,
               'topics': [oracle.EVENT_LOG1, oracle.ORACLE_NAME_HASH, '0x' + TOKEN[2:].rjust(64, '0')],
               'data': '0x', 'blockNumber': '0x71e64f4', 'blockTimestamp': '0x64d264d1',
               'transactionIndex': '0x1', 'logIndex': '0x2',
               'transactionHash': '0x' + '1' * 64, 'blockHash': '0x' + '2' * 64, 'removed': False}
        before = deepcopy(log)
        event = {'name': 'OraclePriceUpdate', 'msgSender': '0x' + '3' * 40,
                 'items': {'token': TOKEN, 'minPrice': str(1 << 200), 'maxPrice': str((1 << 200) + 7)},
                 'arrayItems': {}}
        task = {'tokens': {TOKEN: {'symbol': 'ETH', 'token_decimals': 18}}}
        with patch.object(oracle, 'decode_event', return_value=event):
            row = oracle.normalize_log(task, log)
        saved = pq.ParquetFile(pa.BufferReader(parquet_bytes([row]))).read().to_pylist()[0]
        for field in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
            self.assertEqual(saved[field], int(log[field], 16))
            self.assertEqual(saved[field + '_hex'], log[field])
        self.assertEqual(saved['min_price_raw'], str(1 << 200))
        self.assertEqual(saved['max_price_raw'], str((1 << 200) + 7))
        self.assertEqual(saved['min_price_usd'], oracle._scaled_uint(str(1 << 200), 12))
        self.assertIsNone(saved['timestamp'])
        self.assertIsNone(saved['block_timestamp'])
        self.assertEqual(saved['timestamp_status'], 'pending_hash_verified_block_header_join')
        self.assertEqual(log, before)


if __name__ == '__main__':
    unittest.main()
