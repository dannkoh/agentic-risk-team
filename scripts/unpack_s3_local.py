#!/usr/bin/env python3
"""Unpack downloaded pilot files locally, preserving their original contents."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath

import lz4.frame


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=ROOT / '.local/s3-pilot')
    args = parser.parse_args()
    manifest = json.loads((args.directory / 'manifest.json').read_text())
    for entry in manifest['downloads']:
        if entry.get('status') != 'complete':
            continue
        key = PurePosixPath(entry['key'])
        if key.is_absolute() or '..' in key.parts or key.suffix != '.lz4':
            raise ValueError(f'Unsupported archive key: {key}')
        name = key.with_suffix('')
        if name.suffix != '.csv':
            name = name.with_suffix('.jsonl')
        target = args.directory / 'decoded' / name
        if target.exists():
            print(f'Already exists: {target}')
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + '.partial')
        count = 0
        digest = hashlib.sha256()
        dest = temporary.open('xb')
        try:
            with dest, lz4.frame.open(entry['local_path'], 'rb') as source:
                while chunk := source.read(1024 * 1024):
                    count += len(chunk)
                    if count > 256 * 1024 * 1024:
                        raise ValueError('Decoded object exceeds the 256 MiB local extraction limit')
                    dest.write(chunk)
                    digest.update(chunk)
            temporary.rename(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        print(f'{target}\n  {count:,} bytes; decoded SHA-256 {digest.hexdigest()}')


if __name__ == '__main__':
    main()
