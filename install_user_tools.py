#!/usr/bin/env python3
"""Install pinned official binaries under the current user's home, without sudo."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import urllib.request

base = Path.home()
cache = base / '.cache/rain-model-lab/downloads'
opt = base / '.local/opt'
bin_dir = base / '.local/bin'
for directory in (cache, opt, bin_dir):
    directory.mkdir(parents=True, exist_ok=True)

def fetch(repo, tag, name):
    with urllib.request.urlopen(f'https://api.github.com/repos/{repo}/releases/tags/{tag}', timeout=60) as response:
        release = json.load(response)
    asset = next(a for a in release['assets'] if a['name'] == name)
    digest = asset.get('digest', '')
    if not digest or not digest.startswith('sha256:'):
        raise RuntimeError('Missing official asset SHA256: ' + name)
    archive = cache / name

    def checksum():
        hasher = hashlib.sha256()
        with archive.open('rb') as handle:
            for block in iter(lambda: handle.read(8 * 1024 * 1024), b''):
                hasher.update(block)
        return hasher.hexdigest()

    expected = digest.split(':', 1)[1]
    if not (archive.exists() and archive.stat().st_size == asset['size'] and checksum() == expected):
        subprocess.run(['curl', '-fsSL', '--retry', '3', '-C', '-', asset['browser_download_url'], '-o', str(archive)], check=True)
    actual = checksum()
    if actual != expected:
        raise RuntimeError('Checksum mismatch: ' + name)
    record = {'repository': repo, 'tag': tag, 'asset': name, 'sha256': actual,
              'url': asset['browser_download_url'], 'verified': True}
    metadata = cache / 'verified-assets.jsonl'
    with metadata.open('a') as handle:
        handle.write(json.dumps(record) + '\n')
    print(json.dumps(record), flush=True)
    return archive

def unpack(archive, target):
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:*') as bundle:
        bundle.extractall(target, filter='data')

def link(name, root):
    matches = [p for p in root.rglob(name) if p.is_file()]
    if len(matches) != 1:
        raise RuntimeError(f'Ambiguous binary {name}: {matches}')
    dest = bin_dir / name
    if dest.is_symlink() and dest.resolve() == matches[0].resolve():
        return
    if dest.exists() or dest.is_symlink():
        raise RuntimeError('Preserve existing binary: ' + str(dest))
    dest.symlink_to(matches[0])

selected = sys.argv[1] if len(sys.argv) > 1 else 'all'
if selected not in ('all', 'uv', 'ollama', 'llama'):
    raise SystemExit('Expected all, uv, ollama or llama')

if selected in ('all', 'uv'):
    uv_root = opt / 'uv-0.13.0'
    unpack(fetch('astral-sh/uv', '0.13.0', 'uv-x86_64-unknown-linux-gnu.tar.gz'), uv_root)
    link('uv', uv_root)
    print('UV_INSTALL=' + str(uv_root), flush=True)

if selected in ('all', 'ollama'):
    ollama_root = opt / 'ollama-0.40.3'
    unpack(fetch('ollama/ollama', 'v0.40.3', 'ollama-linux-amd64.tar.zst'), ollama_root)
    link('ollama', ollama_root)
    print('OLLAMA_INSTALL=' + str(ollama_root), flush=True)

if selected in ('all', 'llama'):
    llama_root = opt / 'llama-b11429-cuda12.8'
    unpack(fetch('ggml-org/llama.cpp', 'b11429', 'llama-b11429-bin-ubuntu-cuda-12.8-x64.tar.gz'), llama_root)
    unpack(fetch('ggml-org/llama.cpp', 'b11429', 'cudart-llama-b11429-bin-ubuntu-cuda-12.8-x64.tar.gz'), llama_root)
    # The release uses a separate runtime directory. Expose only these bundled
    # libraries beside the binaries ($ORIGIN); libcuda must come from the driver.
    runtime = llama_root / 'cudart-llama-b11429-bin-ubuntu-cuda-12.8-x64'
    binary_root = llama_root / 'llama-b11429'
    for name in ('libcudart.so.12', 'libcublas.so.12', 'libcublasLt.so.12'):
        source = (runtime / name).resolve(strict=True)
        target = binary_root / name
        if target.exists() or target.is_symlink():
            if target.resolve() != source:
                raise RuntimeError('Preserve existing CUDA library: ' + str(target))
        else:
            target.symlink_to(source)
    link('llama-server', llama_root)
    link('llama-bench', llama_root)
    print('LLAMA_INSTALL=' + str(llama_root), flush=True)
