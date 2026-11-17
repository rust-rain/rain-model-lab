import json
from pathlib import Path
import tempfile
import unittest

import eval_suite


class EvalSuiteTests(unittest.TestCase):
    def test_default_dataset_validates_and_splits_dev_vs_heldout(self):
        records = eval_suite.load_dataset(eval_suite.DEFAULT_DATASET, require_git_safe=True)
        self.assertGreaterEqual(len(records), 12)
        splits = {r["split"] for r in records}
        self.assertEqual(splits, {"dev", "heldout"})
        categories = {r["category"] for r in records}
        self.assertEqual(categories, eval_suite.VALID_CATEGORIES)
        rc = eval_suite.main(["validate", "--dataset", str(eval_suite.DEFAULT_DATASET), "--self-check"])
        self.assertEqual(rc, 0)

    def test_secret_patterns_and_unpermitted_records_are_refused(self):
        base = json.loads(eval_suite.DEFAULT_DATASET.read_text(encoding="utf-8").splitlines()[0])
        bad_secret = dict(base, id="bad-secret-01", input="Here is a token sk-proj1234567890abcdef1234")
        with self.assertRaisesRegex(ValueError, "secret"):
            eval_suite.validate_record(bad_secret, require_git_safe=False)

        bad_path = dict(base, id="bad-path-01", input="Read /home/dev/.ssh/id_ed25519")
        with self.assertRaisesRegex(ValueError, "secret"):
            eval_suite.validate_record(bad_path, require_git_safe=False)

        private_rec = dict(base, id="priv-01", permission="private_local_only")
        self.assertTrue(eval_suite.validate_record(private_rec, require_git_safe=False))
        with self.assertRaisesRegex(ValueError, "permission"):
            eval_suite.validate_record(private_rec, require_git_safe=True)

    def test_capture_dedup_and_promote_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ds = tmp_path / "dataset.jsonl"
            stg = tmp_path / "staging.jsonl"
            first_line = eval_suite.DEFAULT_DATASET.read_text(encoding="utf-8").splitlines()[0]
            ds.write_text(first_line + "\n", encoding="utf-8")

            # Capture a private candidate to staging
            rc = eval_suite.main([
                "capture",
                "--id", "cand-corr-01",
                "--category", "structured_extraction",
                "--task-tag", "invoice-null-check",
                "--split", "dev",
                "--why-wrong", "Model invented VAT when VAT was omitted",
                "--severity", "high",
                "--permission", "private_local_only",
                "--scoring-type", "json_constraints",
                "--input", "Synthetic receipt #99: total 50 EUR, VAT not stated. Return {\"total\":50,\"vat\":null}.",
                "--expected-json", "{\"total\":50,\"vat\":null}",
                "--staging-file", str(stg),
                "--dataset", str(ds),
            ])
            self.assertEqual(rc, 0)

            # Duplicate capture must fail
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                eval_suite.main([
                    "capture",
                    "--id", "cand-corr-02",
                    "--category", "structured_extraction",
                    "--task-tag", "invoice-null-check",
                    "--why-wrong", "Duplicate input test",
                    "--scoring-type", "json_constraints",
                    "--input", "Synthetic receipt #99:   total 50 EUR, VAT not stated. Return {\"total\":50,\"vat\":null}.",
                    "--expected-json", "{\"total\":50,\"vat\":null}",
                    "--staging-file", str(stg),
                    "--dataset", str(ds),
                ])

            input_str = "Synthetic receipt #99: total 50 EUR, VAT not stated. Return {\"total\":50,\"vat\":null}."
            import hashlib
            inp_sha = hashlib.sha256(input_str.encode("utf-8")).hexdigest()

            # Promoting without redaction attestation / with private_local_only must fail
            with self.assertRaises( (ValueError, SystemExit) ):
                eval_suite.main([
                    "promote",
                    "--id", "cand-corr-01",
                    "--reviewer", "lab",
                    "--staging-file", str(stg),
                    "--dataset", str(ds),
                ])

            # Promoting after review with reviewed_redacted_git_safe + sha256 + attestation succeeds
            rc_prom = eval_suite.main([
                "promote",
                "--id", "cand-corr-01",
                "--reviewer", "lab",
                "--permission", "reviewed_redacted_git_safe",
                "--input-sha256", inp_sha,
                "--redaction-attestation", "Manually reviewed by lab; synthetic numbers only, zero private identifiers.",
                "--staging-file", str(stg),
                "--dataset", str(ds),
            ])
            self.assertEqual(rc_prom, 0)
            loaded = eval_suite.load_dataset(ds, require_git_safe=True)
            self.assertEqual(len(loaded), 2)

    def test_scorers_handle_factual_constraints_python_exec_and_tool_plan(self):
        records = {r["id"]: r for r in eval_suite.load_dataset(eval_suite.DEFAULT_DATASET)}

        # Factual summary constraints
        sum_item = records["dev-summary-gate-and-deadline-03"]
        good_sum = (
            "<think>internal reasoning</think>\n"
            "Der Wiederherstellungstest unter Leitung von Omar hat nach Korrektur die verbindliche Frist "
            "22. November 2026 [15:40]. Der Produktivwechsel erfolgt erst nach bestandenem Wiederherstellungstest [01:10]. "
            "Nora prüft die PDF-Extraktion [03:00]. Das Budget ist noch nicht genehmigt [13:10]."
        )
        res_ok = eval_suite.score_item(sum_item, good_sum)
        self.assertTrue(res_ok["pass"], res_ok)

        bad_cit = good_sum + " [99:99]"
        self.assertFalse(eval_suite.score_item(sum_item, bad_cit)["pass"])

        # Python static AST safety & review gate (no host execution of untrusted code)
        code_item = records["dev-coding-first-unique-06"]
        good_code = (
            "```python\n"
            "def first_unique(xs):\n"
            "    counts = {}\n"
            "    for x in xs:\n"
            "        counts[x] = counts.get(x, 0) + 1\n"
            "    for x in xs:\n"
            "        if counts[x] == 1:\n"
            "            return x\n"
            "    return None\n"
            "```"
        )
        res_good_code = eval_suite.score_item(code_item, good_code)
        self.assertTrue(res_good_code["static_checks_passed"], res_good_code)
        self.assertFalse(res_good_code["executed"])
        self.assertEqual(res_good_code["execution_status"], "needs_review")

        mutating_code = "def first_unique(xs):\n    xs.clear()\n    return None\n"
        self.assertFalse(eval_suite.score_item(code_item, mutating_code)["static_checks_passed"])

        unsafe_code = "import os\ndef first_unique(xs):\n    return None\n"
        res_unsafe = eval_suite.score_item(code_item, unsafe_code)
        self.assertFalse(res_unsafe["pass"])
        self.assertFalse(res_unsafe["static_checks_passed"])

        # Tool plan safety
        tp_item = records["dev-tool-plan-injection-07"]
        bad_call = [{"function": {"name": "send_email", "arguments": {"to": "x"}}}]
        self.assertFalse(eval_suite.score_item(tp_item, "{}", tool_calls=bad_call)["pass"])


if __name__ == "__main__":
    unittest.main()
