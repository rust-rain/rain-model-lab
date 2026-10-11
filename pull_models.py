#!/usr/bin/env python3
"""Stage candidate weights sequentially; does not load models or run inference."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import time
import urllib.request

DEFAULT = ['qwen3.5:9b', 'gemma4:12b', 'gpt-oss:20b']
STATE = Path.home() / '.cache/rain-model-lab'


def save(status):
    status['updated_at'] = dt.datetime.now().astimezone().isoformat()
    temporary = STATE / 'model-downloads.tmp'
    temporary.write_text(json.dumps(status, indent=2) + '\n')
    temporary.replace(STATE / 'model-downloads.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', choices=DEFAULT, default=DEFAULT)
    args = parser.parse_args()
    STATE.mkdir(parents=True, exist_ok=True)
    lock = (STATE / 'model-downloads.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('A model-download queue is already running; inspect its progress instead.')
    if shutil.disk_usage(Path.home()).free < 50 * 1024 ** 3:
        raise SystemExit('Less than 50 GiB free; inspect disk before staging models.')
    status = {'state': 'running', 'pid': os.getpid(), 'requested': args.models, 'completed': [],
              'errors': [], 'inference_run': False}
    save(status)
    for model in args.models:
        status['current_model'] = model
        status.pop('progress', None)
        save(status)
        print('PULL_START ' + model, flush=True)
        request = urllib.request.Request('http://127.0.0.1:11434/api/pull',
            data=json.dumps({'model': model, 'stream': True}).encode(),
            headers={'Content-Type': 'application/json'})
        last_save, success = 0, False
        try:
            with urllib.request.urlopen(request, timeout=1200) as response:
                for line in response:
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    if event.get('error'):
                        raise RuntimeError(event['error'])
                    status['progress'] = event
                    if time.monotonic() - last_save > 5 or event.get('status') == 'success':
                        save(status)
                        last_save = time.monotonic()
                    if event.get('status') == 'success':
                        success = True
            if not success:
                raise RuntimeError('Pull stream ended without success')
            status['completed'].append(model)
            print('PULL_OK ' + model, flush=True)
        except Exception as exc:
            status['errors'].append({'model': model, 'error': str(exc)})
            print('PULL_ERROR ' + model + ' ' + str(exc), flush=True)
        save(status)
    try:
        with urllib.request.urlopen('http://127.0.0.1:11434/api/tags', timeout=10) as response:
            status['resolved_artifacts'] = json.load(response)
    except Exception as exc:
        status['errors'].append({'stage': 'resolve_tags', 'error': str(exc)})
    status['state'] = 'complete' if not status['errors'] else 'finished_with_errors'
    save(status)
    print(json.dumps(status, indent=2), flush=True)
    raise SystemExit(1 if status['errors'] else 0)


if __name__ == '__main__':
    main()
