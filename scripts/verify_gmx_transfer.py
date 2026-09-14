#!/usr/bin/env python3
"""Verify a relocated GMX handoff against its relative-path transfer manifest.

This reads local files only. It neither downloads data nor rewrites provenance.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    manifest_path = root / 'TRANSFER_MANIFEST.json'
    if not manifest_path.is_file():
        parser.error('TRANSFER_MANIFEST.json is missing; extract the handoff archive first')
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('format_version') != 1 or not manifest.get('files'):
        parser.error('Unsupported or empty transfer manifest')
    failures, seen, total = [], set(), 0
    for item in manifest['files']:
        name = item['path']
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or name in seen:
            failures.append(name + ': unsafe or duplicate path')
            continue
        seen.add(name)
        path = root.joinpath(*relative.parts)
        if root not in path.resolve().parents or path.is_symlink():
            failures.append(name + ': path escapes root or is a symbolic link')
        elif not path.is_file():
            failures.append(name + ': missing file')
        elif path.stat().st_size != item['bytes']:
            failures.append(name + ': byte count mismatch')
        elif digest(path) != item['sha256']:
            failures.append(name + ': SHA-256 mismatch')
        else:
            total += item['bytes']
    print(json.dumps({'root': str(root), 'files_checked': len(manifest['files']),
                      'verified_bytes': total, 'failures': failures,
                      'network_requests': 0}, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
