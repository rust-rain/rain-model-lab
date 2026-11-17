import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
from asr_probe import read_pcm_wave, word_error_rate


class WordErrorRateTests(unittest.TestCase):
    def test_substitution_deletion_and_insertions(self):
        self.assertEqual(word_error_rate('a b', 'a c'), 0.5)
        self.assertEqual(word_error_rate('a b c', ''), 1)
        self.assertEqual(word_error_rate('a', 'a b c'), 2)
        self.assertEqual(word_error_rate('Ёж, hello!', 'еж hello'), 0)

    def test_read_pcm_wave_decodes_pcm16_without_pyav(self):
        class FakeSamples:
            def astype(self, _):
                return self
            def reshape(self, *args):
                return self
            def mean(self, axis=1):
                return self
            def __truediv__(self, denom):
                return self

        fake_samples = FakeSamples()
        fake_np = SimpleNamespace(
            float32='float32',
            frombuffer=lambda buf, dtype=None: fake_samples,
        )
        fake_scipy = SimpleNamespace(signal=SimpleNamespace(resample_poly=lambda s, up, down: s))
        with tempfile.NamedTemporaryFile(suffix='.wav') as tmp:
            with wave.open(tmp.name, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes(b'\x00\x40\x00\xc0')
            with patch.dict(sys.modules, {'numpy': fake_np, 'scipy': fake_scipy, 'scipy.signal': fake_scipy.signal}):
                out = read_pcm_wave(tmp.name)
        self.assertIs(out, fake_samples)


if __name__ == '__main__':
    unittest.main()
