#!/usr/bin/env python3
"""Resumable evidence collection for the fixed 2026-11-15 synthetic campaign."""
import argparse
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys

import benchmark_session as bs

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', default=['qwen3.5:9b', 'gemma4:12b', 'gpt-oss:20b'])
    parser.add_argument('--repetitions', type=int, default=3)
    parser.add_argument('--model-timeout', type=float, default=1800)
    parser.add_argument('--skip-reviews', action='store_true')
    args = parser.parse_args()
    stamp = dt.datetime.now().astimezone().strftime('%Y-%m-%d-%H%M%S')
    directory = HERE / 'results' / ('campaign-' + stamp)
    directory.mkdir(parents=True, exist_ok=False)
    state = {'started_at': dt.datetime.now().astimezone().isoformat(),
             'models': args.models, 'repetitions': args.repetitions, 'stages': [],
             'done': False, 'directory': str(directory)}
    state_path = directory / 'progress.json'

    def save():
        temp = state_path.with_suffix('.tmp')
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
        temp.replace(state_path)

    save()
    for index, model in enumerate(args.models):
        thinking = 'low' if model.startswith('gpt-oss:') else 'off'
        common = ['--context', '4096', '--thinking', thinking, '--max-tokens', '1024', '--timeout', '180']
        stages = [('core', [sys.executable, str(HERE / 'benchmark_session.py'),
                           '--models', model, '--cases', str(HERE / '2026-11-15-combined-cases.json'),
                           '--repetitions', str(args.repetitions), '--model-timeout', str(args.model_timeout),
                           '--output-dir', str(directory / (str(index) + '-core')), *common])]
        if not args.skip_reviews:
            stages += [
                ('writing', [sys.executable, str(HERE / 'review_tasks.py'), '--model', model, *common]),
                ('transcript', [sys.executable, str(HERE / 'summarize_document.py'), '--model', model,
                                '--input', str(HERE / 'fixtures/2026-11-15-synthetic-meeting.txt'),
                                '--chunk-chars', '3000', *common]),
            ]
        for stage, cmd in stages:
            state['active_model'], state['active_stage'] = model, stage
            save()
            prefix = str(index) + '-' + stage
            stdout, stderr = directory / (prefix + '.stdout.log'), directory / (prefix + '.stderr.log')
            row = {'model': model, 'stage': stage, 'thinking': thinking,
                   'stdout': str(stdout), 'stderr': str(stderr), 'command': cmd}
            try:
                rc, timed_out, samples = bs.run_model_subprocess(
                    cmd, stdout, stderr, args.model_timeout + 45, 'http://127.0.0.1:11434', 1)
                telemetry_path = directory / (prefix + '.telemetry.jsonl')
                telemetry_path.write_text(''.join(json.dumps(s) + '\n' for s in samples))
                row.update(returncode=rc, timed_out=timed_out,
                           telemetry=bs.summarize_telemetry(samples, 1))
            except Exception as exc:
                row['error'] = str(exc)
            state['stages'].append(row)
            save()
            print(json.dumps({'model': model, 'stage': stage, 'returncode': row.get('returncode'),
                              'timed_out': row.get('timed_out'), 'directory': str(directory)}), flush=True)
    try:
        bs.unload_models('http://127.0.0.1:11434')
    except Exception as exc:
        state['unload_error'] = str(exc)
    state['done'] = True
    state['finished_at'] = dt.datetime.now().astimezone().isoformat()
    save()
    print(json.dumps({'done': True, 'progress': str(state_path)}), flush=True)


if __name__ == '__main__':
    main()
