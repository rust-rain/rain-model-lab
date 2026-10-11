#!/usr/bin/env python3
"""Start a loopback-only, user-owned lab process; no boot service or root changes."""
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request

home = Path.home()
state = home / '.cache/rain-model-lab'
state.mkdir(parents=True, exist_ok=True)
with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1', 11434)) == 0:
        raise SystemExit('Port 11434 is already in use. Inspect the existing process; do not replace it.')
env = os.environ.copy()
env.update({'OLLAMA_HOST': '127.0.0.1:11434',
            'OLLAMA_MODELS': str(home / 'models/ollama'),
            'OLLAMA_NUM_PARALLEL': '1', 'OLLAMA_MAX_LOADED_MODELS': '1',
            'OLLAMA_CONTEXT_LENGTH': '4096', 'OLLAMA_NO_CLOUD': '1'})
log_path = state / 'ollama.log'
with log_path.open('ab') as log:
    process = subprocess.Popen([str(home / '.local/bin/ollama'), 'serve'],
                               env=env, stdin=subprocess.DEVNULL, stdout=log,
                               stderr=log, start_new_session=True)
(state / 'ollama.pid').write_text(str(process.pid) + '\n')
for attempt in range(20):
    if process.poll() is not None:
        raise SystemExit('Ollama stopped. Read ' + str(log_path))
    try:
        with urllib.request.urlopen('http://127.0.0.1:11434/api/version', timeout=2) as response:
            version = json.load(response)
        print(json.dumps({'pid': process.pid, 'api': version, 'log': str(log_path),
                          'boot_service': False, 'host': env['OLLAMA_HOST']}))
        break
    except OSError:
        time.sleep(0.5)
else:
    raise SystemExit('API readiness timed out. Read ' + str(log_path))
