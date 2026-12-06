import json
from pathlib import Path
import subprocess
import sys
import unittest

from grounded import check_answer


ROOT = Path(__file__).resolve().parents[1]
POLICY = (ROOT / "examples/policy.txt").read_text(encoding="utf-8")


class CheckerTests(unittest.TestCase):
    def test_required_examples(self):
        cases = {
            "supported": ["supported"] * 3,
            "unsupported": ["not_supported"] * 2,
            "mixed": ["supported", "not_supported", "contradicted", "not_supported"],
        }
        for name, expected in cases.items():
            with self.subTest(case=name):
                answer = (ROOT / f"examples/{name}.txt").read_text(encoding="utf-8")
                results = check_answer(POLICY, answer)
                self.assertEqual([r["verdict"] for r in results], expected)
                for result in results:
                    for evidence in result["evidence"] or []:
                        self.assertIn(evidence["text"], POLICY)
                        self.assertGreater(evidence["statement"], 0)

    def test_adversarial_claims(self):
        cases = [
            ("You can return unused items within 60 days of delivery.", "contradicted", "conflicting_value"),
            ("You can return used items within 30 days of delivery.", "contradicted", "conflicting_condition"),
            ("You can return items within 30 days of delivery.", "not_supported", "condition_mismatch"),
            ("You can return unused items within 30 days.", "not_supported", "missing_context"),
            ("You can return unused items within 20 days of delivery.", "not_supported", "unresolved_scope"),
            ("Refunds go to store credit.", "contradicted", "conflicting_value"),
            ("Refunds arrive within 5–7 business days after inspection.", "supported", "matching_fact"),
            ("Refunds arrive within 5–7 business days.", "not_supported", "condition_mismatch"),
            ("A receipt and order number is required.", "contradicted", "conflicting_value"),
            ("Return shipping is free.", "contradicted", "conflicting_value"),
            ("Clearance items are not returnable.", "supported", "matching_fact"),
            ("You can return unused items within 30 days of delivery without a receipt.", "not_supported", "uninterpreted_claim"),
            ("Refunds go to the original payment method and include a bonus.", "not_supported", "uninterpreted_claim"),
            ("The moon is made of cheese.", "not_supported", "no_evidence"),
        ]
        for answer, verdict, code in cases:
            with self.subTest(answer=answer):
                result = check_answer(POLICY, answer)[0]
                self.assertEqual((result["verdict"], result["reason_code"]), (verdict, code))

    def test_unknown_domain_exact_match_and_abstention(self):
        reference = "Passwords expire every 90 days."
        self.assertEqual(check_answer(reference, reference)[0]["verdict"], "supported")
        result = check_answer(reference, "Passwords expire every 30 days.")[0]
        self.assertEqual(result["verdict"], "not_supported")

    def test_conflicting_reference_abstains_even_on_exact_match(self):
        reference = "Clearance items can be returned. Clearance items cannot be returned."
        result = check_answer(reference, "Clearance items can be returned.")[0]
        self.assertEqual(result["reason_code"], "ambiguous_reference")
        self.assertEqual(len(result["evidence"]), 2)

    def test_bullets_sentences_and_semicolons(self):
        answer = "- A receipt or order number is required.; Clearance items cannot be returned.\n2. Gift wrapping is available."
        self.assertEqual(len(check_answer(POLICY, answer)), 3)

    def test_empty_input(self):
        for reference, answer in [("", "hello"), (POLICY, "  "), ("- ", "hello"), (POLICY, "- ")]:
            with self.subTest(reference=reference, answer=answer):
                with self.assertRaises(ValueError):
                    check_answer(reference, answer)

    def test_cli_json_and_exit_status(self):
        command = [sys.executable, "-m", "grounded", "--reference", "examples/policy.txt",
                   "--answer", "examples/mixed.txt"]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["summary"],
                         {"supported": 1, "contradicted": 1, "not_supported": 2})
        strict = subprocess.run(command + ["--fail-on-unsupported"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(strict.returncode, 1)

    def test_cli_missing_file_is_clean_error(self):
        result = subprocess.run([sys.executable, "-m", "grounded", "--reference", "missing.txt",
                                 "--answer", "examples/mixed.txt"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
