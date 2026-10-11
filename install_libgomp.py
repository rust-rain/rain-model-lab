#!/usr/bin/env python3
"""Supply llama.cpp's missing OpenMP library without a system package install."""
import hashlib
import json
from pathlib import Path
import subprocess

home = Path.home()
version = '16-20260322-1ubuntu1'
filename = 'libgomp1_' + version + '_amd64.deb'
url = 'https://archive.ubuntu.com/ubuntu/pool/main/g/gcc-16/' + filename
expected = 'add19738c63794d2aa9ac529d3b8aebe2e88980faecb6c1c59f07aefd6c3c314'
cache = home / '.cache/rain-model-lab/downloads'
cache.mkdir(parents=True, exist_ok=True)
archive = cache / filename
if not archive.exists():
    subprocess.run(['curl', '-fsSL', '--retry', '3', url, '-o', str(archive)], check=True)
actual = hashlib.sha256(archive.read_bytes()).hexdigest()
if actual != expected:
    raise RuntimeError('Ubuntu package checksum mismatch')
root = home / '.local/opt' / ('libgomp1-' + version)
subprocess.run(['dpkg-deb', '--extract', str(archive), str(root)], check=True)
source = (root / 'usr/lib/x86_64-linux-gnu/libgomp.so.1').resolve(strict=True)
target = home / '.local/opt/llama-b11429-cuda12.8/llama-b11429/libgomp.so.1'
target.parent.mkdir(parents=True, exist_ok=True)
if target.exists() or target.is_symlink():
    if target.resolve() != source:
        raise RuntimeError('Preserve existing OpenMP library: ' + str(target))
else:
    target.symlink_to(source)
record = {'package': 'libgomp1', 'version': version, 'url': url,
          'sha256': actual, 'metadata_source': 'Server apt-cache show libgomp1, Ubuntu resolute/main amd64',
          'system_package_changed': False, 'linked_at': str(target)}
(cache / 'verified-libgomp.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record))
