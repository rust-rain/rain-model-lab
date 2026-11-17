import json
import unittest

import local_router


class LocalRouterTests(unittest.TestCase):
    def setUp(self):
        self.cfg = local_router.load_config()

    def test_dry_run_never_calls_llm_or_external(self):
        called = []
        res = local_router.route_request(
            self.cfg,
            "structured_extraction",
            "Rechnung R-1",
            dry_run=True,
            llm_caller=lambda *a, **kw: called.append(1),
        )
        self.assertEqual(res["status"], "dry_run_ready")
        self.assertFalse(res["llm_called"])
        self.assertFalse(res["external_call_made"])
        self.assertFalse(res["billing_incurred"])
        self.assertFalse(res["arbitrary_shell_execution"])
        self.assertEqual(called, [])

    def test_deterministic_manifest_and_arithmetic_skip_llm(self):
        payload = json.dumps({
            "operation": "invoice_arithmetic",
            "net_eur": 100,
            "vat_eur": 19,
            "printed_gross_eur": 129,
        })
        res = local_router.route_request(self.cfg, "deterministic_manifest", payload)
        self.assertEqual(res["status"], "completed_deterministic")
        self.assertFalse(res["llm_called"])
        self.assertEqual(res["output"], {
            "printed_gross_eur": 129,
            "calculated_gross_eur": 119.0,
            "consistent": False,
        })

    def test_repair_then_fallback_then_explicit_escalation(self):
        responses = [
            # Primary initial: bad reference prefix and non-ISO date
            {"answer": '{"reference":"Rechnung R-9","amount":50,"currency":"EUR","due_date":"02.12.2026"}', "wall_s": 0.1},
            # Primary repair: fixed!
            {"answer": '{"reference":"R-9","amount":50,"currency":"EUR","due_date":"2026-12-02"}', "wall_s": 0.1},
        ]
        idx = {"i": 0}
        def fake_caller(*args, **kwargs):
            out = responses[idx["i"]]
            idx["i"] += 1
            return out

        res = local_router.route_request(
            self.cfg,
            "structured_extraction",
            "Rechnung R-9, 50 EUR, zahlbar bis 02.12.2026.",
            llm_caller=fake_caller,
            unloader=lambda *a, **kw: None,
        )
        self.assertEqual(res["status"], "draft_needs_semantic_review")
        self.assertEqual(res["selected_stage"], "primary_repair_1")
        self.assertEqual(len(res["attempts"]), 2)

        # Now test full failure -> explicit escalation state without hidden external billing
        bad_caller = lambda *a, **kw: {"answer": '{"reference":"bad","amount":"nan"}', "wall_s": 0.1}
        esc = local_router.route_request(
            self.cfg,
            "structured_extraction",
            "Unparseable input",
            llm_caller=bad_caller,
            unloader=lambda *a, **kw: None,
        )
        self.assertEqual(esc["status"], "escalation_required_local_validation_failed")
        self.assertTrue(esc["escalation_required"])
        self.assertFalse(esc["external_call_made"])
        self.assertFalse(esc["billing_incurred"])
        self.assertEqual(len(esc["attempts"]), 3)  # primary + 1 repair + fallback

    def test_summary_evidence_validator_requires_exact_source_quote_and_timestamp(self):
        source = "[01:10] Lena: Wir wechseln erst nach bestandenem Wiederherstellungstest.\n[15:40] Omar: Frist ist 22. November 2026."
        good = {
            "summary": "Umschaltung erst nach Wiederherstellungstest [01:10]; Frist ist 22. November 2026 [15:40].",
            "evidence": [
                {"claim": "Gate", "quote": "Wir wechseln erst nach bestandenem Wiederherstellungstest.", "timestamp": "01:10"},
                {"claim": "Frist 22.11.2026", "quote": "Frist ist 22. November 2026.", "timestamp": "15:40"},
            ],
        }
        ok, errs = local_router.validate_summary_evidence(good, source, require_terms=["22. November 2026"])
        self.assertTrue(ok, errs)

        bad_quote = {
            "summary": "Frist ist 22. November 2026 [15:40].",
            "evidence": [
                {"claim": "Frist", "quote": "Erfindungszitat nicht im Text", "timestamp": "15:40"}
            ],
        }
        ok2, errs2 = local_router.validate_summary_evidence(bad_quote, source)
        self.assertFalse(ok2)
        self.assertTrue(any("not an exact substring" in e for e in errs2))


if __name__ == "__main__":
    unittest.main()
