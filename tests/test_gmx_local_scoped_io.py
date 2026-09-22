import json
from pathlib import Path
import tempfile
import unittest
from gmx_local_scoped_io import journal_rows


class FakeStore:
    def __init__(self, root): self.root = root
    def write_bytes(self, path, data, immutable=False):
        target = self.root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


class JournalTests(unittest.TestCase):
    def test_valid_final_without_newline_can_receive_next_append(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); path = root/'tasks.jsonl'
            path.write_bytes(b'{"id":"first"}')
            self.assertEqual(list(journal_rows(path,FakeStore(root))),[{'id':'first'}])
            self.assertEqual(path.read_bytes(),b'{"id":"first"}\n')
            with path.open('ab') as file: file.write(b'{"id":"second"}\n')
            self.assertEqual(list(journal_rows(path)),[{'id':'first'},{'id':'second'}])

    def test_torn_tail_preserved_and_only_tail_truncated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); path = root/'tasks.jsonl'
            path.write_bytes(b'{"id":"first"}\n{"id":')
            self.assertEqual(list(journal_rows(path,FakeStore(root))),[{'id':'first'}])
            self.assertEqual(path.read_bytes(),b'{"id":"first"}\n')
            self.assertEqual(next((root/'work/journal-recovery').iterdir()).read_bytes(),b'{"id":')

    def test_interior_error_is_not_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); path=root/'tasks.jsonl'
            data=b'broken\n{"id":"second"}\n';path.write_bytes(data)
            with self.assertRaises(ValueError):list(journal_rows(path,FakeStore(root)))
            self.assertEqual(path.read_bytes(),data)

    def test_locators_recover_original_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'tasks.jsonl'
            path.write_bytes(b'{"id":"one"}\n{"id":"two"}')
            entries=[]
            list(journal_rows(path,FakeStore(root),lambda row,offset,length:entries.append((row,offset,length))))
            with path.open('rb') as stream:
                for row,offset,length in entries:
                    stream.seek(offset);self.assertEqual(json.loads(stream.read(length)),row)


if __name__=='__main__': unittest.main()
