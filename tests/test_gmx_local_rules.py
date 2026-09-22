"""Exact typed configuration values and ambiguous historical key semantics."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_rules as rules


def log():
    return {'address': rules.EMITTER, 'topics': [rules.EVENT_LOG1, rules.EVENT_TOPICS['SetUint'], '0x' + '1' * 64],
            'blockNumber': '0xb292c19', 'blockHash': '0x' + '2' * 64,
            'transactionHash': '0x' + '3' * 64, 'transactionIndex': '0x2',
            'logIndex': '0x4', 'blockTimestamp': '0x65e6b83c', 'removed': False, 'data': '0x'}


def decoded(data='0x', name='SetUint', value=None):
    return {'name': name, 'msgSender': '0x' + '4' * 40,
            'items': {'value': str((1 << 256) - 1) if value is None else value,
                      'baseKey': '0x' + '1' * 64, 'data': data}, 'arrayItems': {}}


class RuleTests(unittest.TestCase):
    def test_boolean_values_survive_native_metadata_normalization(self):
        for value in (True, False):
            for timestamp in ('0x65e6b83c', None):
                source = log()
                source['topics'][1] = rules.EVENT_TOPICS['SetBool']
                if timestamp is None:
                    source.pop('blockTimestamp')
                with patch.object(rules, 'decode_event', return_value=decoded(name='SetBool', value=value)):
                    corrected = rules.normalize_log({}, source)
                    legacy = rules.normalize_log({}, source, normalization_version=1)
                self.assertIs(corrected['value_bool'], value)
                self.assertEqual(corrected['value_raw'], 'true' if value else 'false')
                self.assertIsNone(legacy['value_bool'])
                self.assertEqual({**corrected, 'value_bool': None}, legacy)
        for version in (True, 0, 3, '2'):
            with self.assertRaises(ValueError):
                rules.normalize_log({}, log(), normalization_version=version)

    def test_empty_data_retains_two_storage_key_candidates(self):
        with patch.object(rules, 'decode_event', return_value=decoded()):
            row = rules.normalize_log({}, log())
        self.assertIsNone(row['storage_key'])
        self.assertEqual(row['current_getFullKey_storage_key_candidate'], '0x' + '1' * 64)
        self.assertNotEqual(row['historical_concat_storage_key_candidate'], row['current_getFullKey_storage_key_candidate'])
        self.assertEqual(row['value_raw'], str((1 << 256) - 1))
        self.assertIsNone(row['timestamp'])
        self.assertFalse(row['effective_rule_interval_verified'])

    def test_nonempty_key_agrees_and_rpc_integers_remain_lossless(self):
        source = log(); prior = deepcopy(source)
        with patch.object(rules, 'decode_event', return_value=decoded('0x' + '0' * 64)):
            row = rules.normalize_log({}, source)
        self.assertEqual(row['storage_key'], row['historical_concat_storage_key_candidate'])
        self.assertEqual(row['storage_key'], row['current_getFullKey_storage_key_candidate'])
        for field in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
            self.assertEqual(row[field], int(source[field], 16))
            self.assertEqual(row[field + '_hex'], source[field])
        self.assertEqual(source, prior)

    def test_value_types_and_fixed_topic_vector(self):
        self.assertEqual(rules.EVENT_TOPICS['SetUint'], '0x16451d757d5863173e04605a5bd6de4cad7710cd78c9cc9cd8a3be2ea73de489')
        for name, value in [('SetUint', str((1 << 256) - 1)), ('SetInt', str(-(1 << 255))),
                            ('SetBool', False), ('SetAddress', '0x' + 'a' * 40), ('SetBytes32', '0x' + 'b' * 64)]:
            rules._validate_value(decoded(name=name, value=value))
        for name, value in [('SetUint', '-1'), ('SetInt', str(1 << 255)), ('SetBool', 'false'),
                            ('SetAddress', '0x1234'), ('SetBytes32', '0x1234')]:
            with self.assertRaises(ValueError):
                rules._validate_value(decoded(name=name, value=value))


if __name__ == '__main__':
    unittest.main()
