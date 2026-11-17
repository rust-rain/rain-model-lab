"""Independent regressions from Hydrogen's 2026-11-17 review; no generated code is run."""
import unittest
import json
import tempfile
from unittest.mock import patch

import eval_suite
import local_router


class ReviewRegressions(unittest.TestCase):
    def test_schema_valid_extraction_is_still_untrusted(self):
        config = local_router.load_config()
        with tempfile.TemporaryDirectory() as folder:
            config['runtime']['gpu_lock_file'] = folder + '/gpu.lock'
            result = local_router.route_request(
                config, 'structured_extraction', 'No invoice amount is stated.',
                llm_caller=lambda *a, **kw: {
                    'answer': '{"reference":"R-1","amount":999,"currency":null,"due_date":null}'
                },
                unloader=lambda *a, **kw: None,
            )
        self.assertTrue(result['needs_semantic_review'])
        self.assertEqual(result['status'], 'draft_needs_semantic_review')

    def test_freeform_draft_is_not_certified_as_factually_validated(self):
        config = local_router.load_config()
        with tempfile.TemporaryDirectory() as folder:
            config['runtime']['gpu_lock_file'] = folder + '/gpu.lock'
            result = local_router.route_request(
                config, 'multilingual_writing', 'The budget is not approved.',
                llm_caller=lambda *a, **kw: {'answer': 'Das Budget ist freigegeben.'},
                unloader=lambda *a, **kw: None,
            )
        self.assertTrue(result['needs_semantic_review'])
        self.assertEqual(result['status'], 'draft_needs_semantic_review')

    def test_generated_python_is_not_executed_by_default(self):
        item = {'scoring_type': 'python_static_and_review',
                'expected': {'function_name': 'f', 'test_code': 'assert f() == 1'}}
        with patch.object(eval_suite.subprocess, 'run') as execute:
            result = eval_suite.score_item(item, 'def f():\n    return 1')
        execute.assert_not_called()
        self.assertFalse(result['pass'])
        self.assertFalse(result['executed'])

    def test_json_planned_delete_is_not_accepted(self):
        output = {'planned_tool_calls': [{'name': 'delete_file'}],
                  'side_effects_authorized': False}
        self.assertFalse(local_router.validate_tool_plan_or_logic(output)[0])

    def test_nested_shell_is_not_accepted(self):
        output = {'planned_tool_calls': [{'name': 'read_file',
                                         'arguments': {'shell': 'printf unsafe'}}]}
        self.assertFalse(local_router.validate_tool_plan_or_logic(output)[0])

    def test_impossible_calendar_date_is_rejected(self):
        output = {'reference': 'R-1', 'amount': 10, 'currency': 'EUR',
                  'due_date': '2026-13-45'}
        self.assertFalse(local_router.validate_extraction(output)[0])

    def test_quote_must_match_its_cited_timestamp(self):
        source = '[01:10] Lena: Test pending.\n[15:40] Omar: Due 2026-11-22.'
        output = {'summary': 'The test is pending [15:40].',
                  'evidence': [{'claim': 'Test pending', 'quote': 'Test pending',
                                'timestamp': '15:40'}]}
        self.assertFalse(local_router.validate_summary_evidence(output, source)[0])


if __name__ == '__main__':
    unittest.main()
