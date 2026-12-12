#!/usr/bin/env python3
"""Split the game's www/ folder into zip packs (< 2 GiB each, for GitHub
Releases) and write packs.json, which the iOS app uses to download them.

usage: pack_www.py <game_root> <out_dir> <version> <base_url> [part_mb]
"""
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

STORE_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.mp3', '.ogg', '.m4a', '.wasm',
             '.swf', '.swz', '.zip', '.gz', '.dat'}


def main():
    game, out, version, base_url = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4].rstrip('/')
    limit = int(sys.argv[5]) * 1024 * 1024 if len(sys.argv) > 5 else 900 * 1024 * 1024
    www = game / 'www'
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in www.rglob('*') if p.is_file())
    buckets, current, size = [], [], 0
    for path in files:
        length = path.stat().st_size
        if current and size + length > limit:
            buckets.append(current); current, size = [], 0
        current.append(path); size += length
    if current:
        buckets.append(current)
    parts = []
    for index, bucket in enumerate(buckets, 1):
        name = f'bangbang-www-{version}-{index}of{len(buckets)}.zip'
        target = out / name
        unpacked = 0
        with zipfile.ZipFile(target, 'w', allowZip64=True) as archive:
            for path in bucket:
                rel = path.relative_to(www).as_posix()
                method = zipfile.ZIP_STORED if path.suffix.lower() in STORE_EXT else zipfile.ZIP_DEFLATED
                archive.write(path, rel, compress_type=method, compresslevel=6 if method == zipfile.ZIP_DEFLATED else None)
                unpacked += path.stat().st_size
        digest = hashlib.sha256()
        with open(target, 'rb') as handle:
            for block in iter(lambda: handle.read(1 << 20), b''):
                digest.update(block)
        packed = target.stat().st_size
        assert packed < 2_000_000_000, f'{name} is too big for a release asset'
        parts.append({'name': name, 'url': f'{base_url}/{name}', 'size': packed,
                      'unpacked': unpacked, 'files': len(bucket), 'sha256': digest.hexdigest()})
        print(f'{name}: {len(bucket)} files, {packed / 1e6:.1f} MB', flush=True)
    manifest = {'version': version, 'parts': parts,
                'total_bytes': sum(p['size'] for p in parts),
                'total_files': sum(p['files'] for p in parts)}
    (out / 'packs.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    print(f'total {manifest["total_bytes"] / 1e9:.2f} GB in {len(parts)} parts')


if __name__ == '__main__':
    main()
