#!/usr/bin/env python3
"""One local faster-whisper GPU plumbing check on explicitly synthetic speech."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time
import wave


def read_pcm_wave(path):
    """Decode our PCM16 fixture directly; avoid the incompatible PyAV path."""
    import math
    import numpy as np
    from scipy.signal import resample_poly
    with wave.open(str(path)) as source:
        if source.getsampwidth() != 2 or source.getcomptype() != 'NONE':
            raise ValueError('ASR smoke fixture must be uncompressed PCM16')
        channels, rate = source.getnchannels(), source.getframerate()
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype='<i2')
    samples = samples.astype(np.float32).reshape(-1, channels).mean(axis=1) / 32768.0
    if rate != 16000:
        common = math.gcd(rate, 16000)
        samples = resample_poly(samples, 16000 // common, rate // common)
    return samples.astype(np.float32)


def words(text):
    text = text.casefold().replace('ё', 'е').replace('’', "'")
    return re.sub(r"[^\w']+", ' ', text).split()


def word_error_rate(reference, actual):
    ref, hyp = words(reference), words(actual)
    previous = list(range(len(hyp) + 1))
    for i, left in enumerate(ref, 1):
        current = [i]
        for j, right in enumerate(hyp, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (left != right)))
        previous = current
    return previous[-1] / len(ref) if ref else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    data = json.loads(args.fixture.read_text())
    from faster_whisper import WhisperModel
    import ctranslate2
    started = time.monotonic()
    model = WhisperModel('small', device='cuda', compute_type='int8_float16',
                         download_root=str(Path.home() / 'models/asr'))
    state = {'kind': data['kind'], 'limitation': data['limitation'],
             'model': 'Systran/faster-whisper-small', 'ctranslate2': ctranslate2.__version__,
             'device': 'cuda', 'compute_type': 'int8_float16', 'beam_size': 1,
             'language_forced': True, 'load_and_possible_download_s': time.monotonic() - started,
             'normalization': 'Unicode casefold, punctuation removed, curly apostrophe normalized, Russian yo normalized to ye',
             'samples': []}
    for sample in data['samples']:
        audio = args.output / (sample['language'] + '.wav')
        subprocess.run(['espeak-ng', '-v', sample['voice'], '-s', '150', '-w', str(audio),
                        sample['text']], check=True)
        with wave.open(str(audio)) as wav:
            duration = wav.getnframes() / wav.getframerate()
        started = time.monotonic()
        row = {'language': sample['language'], 'reference': sample['text'], 'audio_s': duration}
        try:
            segments, info = model.transcribe(read_pcm_wave(audio), language=sample['language'],
                                              beam_size=1, temperature=0, vad_filter=False)
            segments = list(segments)  # Full lazy inference must complete before stopping timer.
            row['segments'] = [{'start': s.start, 'end': s.end, 'text': s.text} for s in segments]
            row['transcript'] = ' '.join(s.text.strip() for s in segments)
            row['wer'] = word_error_rate(sample['text'], row['transcript'])
        except Exception as exc:
            row['error'] = str(exc)
        row['wall_s'] = time.monotonic() - started
        row['real_time_factor'] = row['wall_s'] / duration
        state['samples'].append(row)
        (args.output / 'result.json').write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return 1 if any('error' in row for row in state['samples']) else 0


if __name__ == '__main__':
    raise SystemExit(main())
