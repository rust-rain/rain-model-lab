import json
import unittest
from unittest.mock import patch

import runner


class FakeResponse:
    def __init__(self, events):
        self.lines = [json.dumps(e).encode() + b'\n' for e in events]

    def __enter__(self):
        return iter(self.lines)

    def __exit__(self, *args):
        return False


class RunnerTests(unittest.TestCase):
    def test_fixture_reference_round_trip(self):
        data = runner.read_cases(runner.HERE / 'cases.json')
        self.assertEqual(len(data['cases']), 10)
        for case in data['cases']:
            self.assertEqual(runner.parse_answer(json.dumps(case['expected'])), case['expected'])

    def test_malformed_output_is_not_accepted(self):
        with self.assertRaises(ValueError):
            runner.parse_answer('The answer is probably 18400')

    def test_semantic_numeric_equality_does_not_accept_boolean_as_integer(self):
        self.assertTrue(runner.semantic_json_equal({'total': 100.0}, {'total': 100}))
        self.assertFalse(runner.semantic_json_equal({'total': True}, {'total': 1}))
        self.assertFalse(runner.semantic_json_equal([1, 2], [2, 1]))
        self.assertFalse(runner.semantic_json_equal({'x': 1, 'extra': 2}, {'x': 1}))

    def test_partial_stream_events_survive_missing_final_marker(self):
        saved = []
        args = self.args()
        args.event_sink = lambda event, elapsed: saved.append(event)
        with patch('urllib.request.urlopen', return_value=FakeResponse([
            {'message': {'content': '{"partial":'}}, {'message': {'content': '1}'}}])):
            with self.assertRaisesRegex(RuntimeError, 'without a final'):
                runner.request_model(args, 'system', 'question')
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[-1]['message']['content'], '1}')

    def test_native_tool_calls_are_retained_even_without_text(self):
        calls = [{'function': {'name': 'read_file', 'arguments': {'path': '/lab/report.txt'}}}]
        with patch('urllib.request.urlopen', return_value=FakeResponse([
            {'message': {'content': '', 'tool_calls': calls}, 'done': True, 'done_reason': 'stop'}])):
            result = runner.request_model(self.args(), 'system', 'question')
        self.assertEqual(result['tool_calls'], calls)
        self.assertEqual(result['answer'], '')

    def test_fenced_json(self):
        fence = chr(96) * 3
        self.assertEqual(runner.parse_answer(fence + 'json\n{"x":1}\n' + fence), {'x': 1})

    def test_incomplete_stream_is_an_error(self):
        with patch('urllib.request.urlopen', return_value=FakeResponse([{'message': {'content': '{}'}}])):
            with self.assertRaisesRegex(RuntimeError, 'without a final'):
                runner.request_model(self.args(), 'system', 'question')

    def test_stream_and_cached_prompt_accounting(self):
        events = [{'message': {'content': '{"x":'}}, {'message': {'content': '1}'}},
                  {'done': True, 'done_reason': 'stop', 'eval_count': 10,
                   'eval_duration': 1000000000, 'prompt_eval_count': 20,
                   'prompt_eval_cached_count': 15, 'prompt_eval_duration': 1000000000}]
        with patch('urllib.request.urlopen', return_value=FakeResponse(events)):
            result = runner.request_model(self.args(), 'system', 'question')
        self.assertEqual(result['answer'], '{"x":1}')
        self.assertEqual(result['prompt_tokens_per_s'], 5)
        self.assertEqual(result['native_generated_tokens_per_s'], 10)
        self.assertIsNotNone(result['first_visible_answer_s'])

    @staticmethod
    def args():
        from types import SimpleNamespace
        return SimpleNamespace(model='test-only', thinking='off', seed=42,
                               context=4096, max_tokens=1024,
                               url='http://127.0.0.1:11434', timeout=3)


if __name__ == '__main__':
    unittest.main()
