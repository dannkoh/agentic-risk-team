"""Offline capacity checks between configurable full filesystem inventories."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_store as storage


class DiskRefreshTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = {'data_root': str(self.root), 'minimum_free_bytes': 1000,
                       'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 20_000}
        self.walk = self.patch('disk_usage', return_value=(0, 0))
        volume_patch = patch.object(storage.shutil, 'disk_usage',
                                   return_value=SimpleNamespace(total=100_000, free=90_000))
        self.volume = volume_patch.start()
        self.addCleanup(volume_patch.stop)
        clock_patch = patch.object(storage.time, 'monotonic', return_value=1000.0)
        self.clock = clock_patch.start()
        self.addCleanup(clock_patch.stop)

    def patch(self, name, **kwargs):
        mock_patch = patch.object(storage, name, **kwargs)
        result = mock_patch.start()
        self.addCleanup(mock_patch.stop)
        return result

    def store(self, **overrides):
        (self.root / 'config.json').write_text(json.dumps(self.config | overrides))
        return storage.Store(self.root)

    def test_absent_setting_preserves_sixty_second_cadence(self):
        store = self.store()
        self.assertEqual(store.disk_usage_refresh_seconds, 60)
        self.assertNotIn('disk_usage_refresh_seconds', store.config)
        self.assertEqual(self.walk.call_count, 1)
        self.clock.return_value = 1059.999
        store.guard(0)
        self.assertEqual(self.walk.call_count, 1)
        self.clock.return_value = 1060
        store.guard(0)
        self.assertEqual(self.walk.call_count, 2)
        self.assertEqual(store.last_measure, 1060)

    def test_configured_three_hundred_second_cadence_uses_monotonic_time(self):
        store = self.store(disk_usage_refresh_seconds=300)
        for now in (1060, 1299.999):
            self.clock.return_value = now
            store.guard(0)
            self.assertEqual(self.walk.call_count, 1)
        self.walk.return_value = (123, 4096)
        self.clock.return_value = 1300
        store.guard(0)
        self.assertEqual(self.walk.call_count, 2)
        self.assertEqual((store.logical_bytes, store.allocated_bytes), (123, 4096))
        self.clock.return_value = 1599.999
        store.guard(0)
        self.assertEqual(self.walk.call_count, 2)
        self.clock.return_value = 1600
        store.guard(0)
        self.assertEqual(self.walk.call_count, 3)

    def test_invalid_settings_rejected_before_initial_inventory(self):
        for value in (True, False, 59, 3601, 0, -1, 60.0, '300', None, [], {}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'disk_usage_refresh_seconds'):
                    self.store(disk_usage_refresh_seconds=value)
        self.walk.assert_not_called()
        self.volume.assert_not_called()

    def test_inclusive_integer_bounds_are_accepted(self):
        for value in (60, 3600):
            with self.subTest(value=value):
                self.assertEqual(self.store(disk_usage_refresh_seconds=value).disk_usage_refresh_seconds, value)

    def test_fresh_free_space_is_checked_between_full_inventories(self):
        store = self.store(disk_usage_refresh_seconds=300)
        calls = self.volume.call_count
        self.clock.return_value = 1001
        self.volume.return_value = SimpleNamespace(total=100_000, free=1000)
        store.guard(0)  # The exact reserve is allowed.
        with self.assertRaisesRegex(storage.DiskReserveError, 'Free space reserve'):
            store.guard(1)
        self.assertEqual(self.volume.call_count, calls + 2)
        self.assertEqual(self.walk.call_count, 1)

    def test_incremental_bytes_and_replacement_overlap_remain_enforced(self):
        store = self.store(disk_usage_refresh_seconds=300)
        self.clock.return_value = 1001
        store.write_bytes('output.bin', b'x' * 5000)
        self.assertEqual(store.logical_bytes, 5000)
        store.guard(15_000)
        with self.assertRaisesRegex(storage.DiskReserveError, 'Dataset allowance'):
            store.guard(15_001)
        # Even replacement must reserve its full temporary body plus overhead.
        with self.assertRaisesRegex(storage.DiskReserveError, 'Dataset allowance'):
            store.write_bytes('output.bin', b'y' * 7000)
        self.assertEqual((self.root / 'output.bin').read_bytes(), b'x' * 5000)
        self.assertFalse((self.root / 'output.bin.tmp').exists())
        self.assertEqual(self.walk.call_count, 1)

    def test_outstanding_reservations_still_count_between_full_inventories(self):
        store = self.store(disk_usage_refresh_seconds=300)
        self.clock.return_value = 1001
        with store.reserve_capacity(15_000):
            store.guard(15_000)  # The owning operation receives its reservation credit.
            with self.assertRaisesRegex(storage.DiskReserveError, 'Dataset allowance'):
                with store.reserve_capacity(5001):
                    self.fail('Nested reservation exceeded the allowance')
        self.assertFalse(store._reservations)
        self.assertEqual(self.walk.call_count, 1)


if __name__ == '__main__':
    unittest.main()
