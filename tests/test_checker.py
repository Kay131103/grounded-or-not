import json
from pathlib import Path
import subprocess
import sys
import unittest

from grounded import check_answer
from grounded.checker import split_claims
from grounded.evaluate import evaluate


ROOT = Path(__file__).resolve().parents[1]
POLICY = (ROOT / "examples/policy.txt").read_text(encoding="utf-8")


class CheckerTests(unittest.TestCase):
    def verdict(self, reference, answer):
        return check_answer(reference, answer)[0]["verdict"]

    def test_currency_amounts_preserve_currency_and_rate(self):
        cases = [
            ("The fee is 5 dollars per day.", "The fee is $5 per day.", "supported"),
            ("The fee is 5 dollars per day.", "The fee is 10 dollars per day.", "contradicted"),
            ("The fee is 5.50 euros.", "The fee is €5.50.", "supported"),
            ("The fee is 5.50 euros.", "The fee is €5.05.", "contradicted"),
            ("The fee is 5 dollars.", "The fee is 5 euros.", "uncertain"),
            ("The fee is $5.", "The fee is 5 USD.", "uncertain"),
            ("The fee is 5 dollars per day.", "The fee is 5 dollars per week.", "not_supported"),
            ("The fee is $1,000.", "The fee is $1,500.", "uncertain"),
            ("The fee is five pounds.", "The fee is £5.", "supported"),
            ("The fee is 50 rupees.", "The fee is ₹50.", "supported"),
        ]
        for reference, answer, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_identification_paraphrase_keeps_required_details(self):
        reference = "Borrowers must present photo identification at collection."
        self.assertEqual(self.verdict(reference, "Borrowers must show photo ID when collecting equipment."), "supported")
        for answer in ["Borrowers must show identification when collecting equipment.",
                       "Borrowers can show photo ID when collecting equipment.",
                       "Borrowers must show photo ID after collection.",
                       "Borrowers must show photo ID."]:
            with self.subTest(answer=answer):
                self.assertNotEqual(self.verdict(reference, answer), "supported")

    def test_count_quantities_and_policy_allowances(self):
        cases = [
            ("The hall seats 80 people.", "The hall seats 100 people.", "contradicted"),
            ("The hall seats 80 people.", "The hall seats 80 persons.", "supported"),
            ("The quiz has ten questions.", "The quiz has 10 questions.", "supported"),
            ("The quiz has ten questions.", "The quiz has 12 questions.", "contradicted"),
            ("Each member may bring one guest.", "Each member may bring three guests.", "contradicted"),
            ("Each applicant may upload two attachments.", "Each applicant may upload four attachments.", "contradicted"),
            ("Each member may bring three guests.", "Each member may bring one guest.", "uncertain"),
            ("Members can upload 3 files.", "Members can upload 5 files.", "uncertain"),
            ("Each member may stay 3 days.", "Each member may stay 5 days.", "uncertain"),
            ("Section 5 permits exports.", "Section 6 permits exports.", "uncertain"),
        ]
        for reference, answer, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_rate_basis_preserved(self):
        for rate in ("day", "week", "visit", "person"):
            with self.subTest(rate=rate):
                result = check_answer("Service costs 20 dollars per hour.", f"Service costs 20 dollars per {rate}.")[0]
                self.assertEqual(result["verdict"], "not_supported")
                self.assertEqual(result["reason_code"], "changed_rate_basis")
        self.assertEqual(self.verdict("Service costs 20 dollars per hour.", "Service costs 30 dollars per hour."), "contradicted")

    def test_inspection_roles_conditions_and_negation(self):
        reference = "Staff inspect devices before checkout."
        self.assertEqual(self.verdict(reference, "Devices are inspected by staff before checkout."), "supported")
        self.assertEqual(self.verdict(reference, "Devices are not inspected by staff before checkout."), "contradicted")
        for answer in ["Devices inspect staff before checkout.", "Devices are inspected by borrowers before checkout.",
                       "Devices are inspected by staff after checkout.", "Devices are inspected by staff."]:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), "not_supported")

    def test_equipment_policy_regressions(self):
        folder = ROOT / "examples/equipment-loans"
        reference = (folder / "policy.txt").read_text(encoding="utf-8")
        for case in json.loads((folder / "expected.json").read_text(encoding="utf-8")):
            with self.subTest(case=case["id"]):
                self.assertEqual(self.verdict(reference, case["answer"]), case["expected"])

    def test_evaluation_cli_shared_reference(self):
        result = subprocess.run([sys.executable, "-m", "grounded.evaluate", "--cases",
                                 "examples/equipment-loans/expected.json", "--reference",
                                 "examples/equipment-loans/policy.txt"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["cases"], report["correct"]), (12, 12))

    def test_required_examples(self):
        cases = {"supported": ["supported"] * 3, "unsupported": ["not_supported"] * 2,
                 "mixed": ["supported", "uncertain", "contradicted", "not_supported"]}
        for name, expected in cases.items():
            with self.subTest(case=name):
                results = check_answer(POLICY, (ROOT / f"examples/{name}.txt").read_text(encoding="utf-8"))
                self.assertEqual([r["verdict"] for r in results], expected)
                for result in results:
                    for evidence in result["evidence"] or []:
                        self.assertEqual(split_claims(POLICY)[evidence["statement"] - 1], evidence["text"])

    def test_quantity_rules_do_not_depend_on_subject(self):
        for subject in ["Warranty coverage", "The training session", "Temporary access", "Data retention"]:
            for value in [1, 3, 17]:
                with self.subTest(subject=subject, value=value):
                    reference = f"{subject} lasts {value} days."
                    self.assertEqual(self.verdict(reference, f"{subject} lasts {value * 24} hours."), "supported")
                    self.assertEqual(self.verdict(reference, f"{subject} lasts {value + 1} days."), "contradicted")

    def test_units_ranges_and_bounds(self):
        cases = [
            ("Processing takes 1.5 hours.", "Processing takes 90 minutes.", "supported"),
            ("Processing takes exactly 2 hours.", "Processing takes 2 hours.", "supported"),
            ("Processing takes 1-2 hours.", "Processing takes 3-4 hours.", "contradicted"),
            ("Processing takes 1-3 hours.", "Processing takes 2-4 hours.", "uncertain"),
            ("Processing takes 2 business days.", "Processing takes 48 hours.", "not_supported"),
            ("Processing takes 1 month.", "Processing takes 30 days.", "uncertain"),
            ("Processing finishes within 5 days.", "Processing finishes within 3 days.", "not_supported"),
            ("Customers can upload 5 files.", "You can upload 3 files.", "uncertain"),
            ("At most 5 devices are allowed.", "No more than 5 devices are allowed.", "supported"),
        ]
        for reference, answer, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_time_unit_conversion_and_window_direction(self):
        cases = [
            ("Access expires within 1 year.", "Access expires within 12 months.", "supported"),
            ("Access expires within 12 months.", "Access expires within 1 year.", "supported"),
            ("Access expires within 1 year.", "Access expires within 11 months.", "not_supported"),
            ("Processing finishes within 30 days.", "Processing finishes within 90 days.", "supported"),
            ("Processing finishes within 90 days.", "Processing finishes within 30 days.", "not_supported"),
            ("At most 3 devices are allowed.", "At most 5 devices are allowed.", "supported"),
            ("At most 5 devices are allowed.", "At most 3 devices are allowed.", "not_supported"),
            ("Backups run weekly.", "Backups run every 168 hours.", "supported"),
            ("Processing takes 2 business days.", "Processing takes 2 days.", "not_supported"),
        ]
        for reference, answer, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_negation_requirements_and_permissions(self):
        cases = [
            ("Guests can export records.", "Guests cannot export records.", "contradicted"),
            ("Guests are allowed to export records.", "Guests can export records.", "supported"),
            ("Customers are required to verify identity.", "You must verify identity.", "supported"),
            ("Identity verification is mandatory.", "Identity verification is optional.", "contradicted"),
            ("Subscriptions do not renew automatically.", "Subscriptions renew automatically.", "contradicted"),
            ("Customers can delete records.", "You must delete records.", "not_supported"),
            ("All guests can export records.", "Not all guests can export records.", "uncertain"),
        ]
        for reference, answer, expected in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_conditions_and_time_origins_are_preserved(self):
        for suffix in ["if identity is verified", "unless an invoice is overdue",
                       "after approval", "before renewal", "only when logged in"]:
            reference = f"Customers can close accounts {suffix}."
            with self.subTest(condition=suffix):
                self.assertEqual(self.verdict(reference, f"You can close accounts {suffix}."), "supported")
                result = check_answer(reference, "You can close accounts.")[0]
                self.assertEqual((result["verdict"], result["reason_code"]), ("not_supported", "missing_condition"))
        self.assertEqual(self.verdict("Access expires 7 days after signup.",
                                      "Access expires 7 days after cancellation."), "not_supported")

    def test_overlap_and_word_order_are_not_proof(self):
        for reference, answer, expected in [
            ("Admins approve customers.", "Customers approve admins.", "not_supported"),
            ("Admins can delete records.", "Customers can delete records.", "not_supported"),
            ("A receipt or order number is required.", "A receipt and order number is required.", "not_supported"),
            ("Customers can cancel online.", "Customers can cancel online and get a bonus.", "uncertain"),
            ("Customers can return unused items.", "Customers can return items.", "not_supported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(self.verdict(reference, answer), expected)

    def test_active_passive_preserves_roles_and_negation(self):
        for actor, other in [("a manager", "a customer"), ("an auditor", "a clerk"), ("Alice", "Bob")]:
            for verb, participle in [("approve", "approved"), ("verify", "verified"), ("review", "reviewed")]:
                reference = f"{actor} must {verb} records."
                with self.subTest(actor=actor, verb=verb):
                    self.assertEqual(self.verdict(reference, f"Records must be {participle} by {actor}."), "supported")
                    self.assertEqual(self.verdict(reference, f"Records must be {participle} by {other}."), "not_supported")
                    self.assertEqual(self.verdict(reference, f"Records must not be {participle} by {actor}."), "contradicted")
                    self.assertEqual(self.verdict(reference, f"{actor} must be {participle} by records."), "not_supported")

    def test_nominal_requirements_keep_modality_and_actor(self):
        self.assertEqual(self.verdict("An auditor must verify records.", "Records need an auditor's verification."), "supported")
        self.assertEqual(self.verdict("An auditor can verify records.", "Records need an auditor's verification."), "not_supported")
        self.assertEqual(self.verdict("An auditor must verify records.", "Records need a manager's verification."), "not_supported")

    def test_passive_quantities_and_conditions(self):
        reference = "The service retains records for 48 hours after closure."
        self.assertEqual(self.verdict(reference, "Records are retained by the service for two days after closure."), "supported")
        self.assertEqual(self.verdict(reference, "Records are retained by the service for three days after closure."), "contradicted")
        self.assertEqual(self.verdict(reference, "Records are retained by the service for two days."), "not_supported")
        self.assertEqual(self.verdict(reference, "Records are retained by the service for two days after signup."), "not_supported")

    def test_frequency_and_personal_scope(self):
        for adverb, period in [("daily", "day"), ("weekly", "week"), ("monthly", "month"), ("annually", "year")]:
            with self.subTest(adverb=adverb):
                self.assertEqual(self.verdict(f"Backups run {adverb}.", f"Your backup runs each {period}."), "supported")
                self.assertEqual(self.verdict(f"Your backup runs {adverb}.", f"Backups run each {period}."), "not_supported")
        self.assertEqual(self.verdict("Backups run weekly.", "Backups run daily."), "contradicted")
        self.assertEqual(self.verdict("The monthly report is required.", "The daily report is required."), "uncertain")

    def test_compound_components_and_original_evidence(self):
        answer = "Backups run daily and are encrypted."
        for extra, expected in [("", "not_supported"), ("Backups are encrypted.", "supported"),
                                ("Backups are not encrypted.", "contradicted")]:
            with self.subTest(extra=extra):
                reference = f"Backups run daily. {extra}"
                result = check_answer(reference, answer)[0]
                self.assertEqual(result["verdict"], expected)
                self.assertEqual(len(result["components"]), 2)
                self.assertEqual(result["components"][0]["verdict"], "supported")
                for component in result["components"]:
                    for evidence in component["evidence"] or []:
                        self.assertEqual(evidence["text"], split_claims(reference)[evidence["statement"] - 1])
        projected = check_answer(answer, "Backups are encrypted.")[0]
        self.assertEqual(projected["verdict"], "supported")
        self.assertEqual(projected["evidence"], [{"text": answer, "statement": 1}])

    def test_compound_scopes_do_not_leak(self):
        cases = [
            ("Backups run daily and are encrypted if premium is active.", "Backups are encrypted."),
            ("Managers do not approve invoices and delete records.", "Managers delete records."),
            ("Managers can only approve and delete records together.", "Managers can delete records."),
        ]
        for reference, answer in cases:
            with self.subTest(reference=reference):
                self.assertNotEqual(self.verdict(reference, answer), "supported")

    def test_compound_conflicting_reference(self):
        reference = "Backups run daily and are encrypted. Backups are not encrypted."
        result = check_answer(reference, "Backups are encrypted.")[0]
        self.assertEqual(result["verdict"], "uncertain")
        self.assertEqual(result["reason_code"], "conflicting_reference")

    def test_unsupported_verb_forms_and_modifiers_are_not_erased(self):
        reference = "Managers approve invoices."
        for answer in ["Managers approved invoices.", "Managers automatically approve invoices.",
                       "Managers will approve invoices.", "Managers approve verified invoices."]:
            with self.subTest(answer=answer):
                self.assertNotEqual(self.verdict(reference, answer), "supported")

    def test_conflicting_reference_even_when_one_match_is_exact(self):
        cases = [
            ("Guests can export records. Guests cannot export records.", "Guests can export records."),
            ("Sessions last 2 hours. Sessions last 3 hours.", "Sessions last 2 hours."),
        ]
        for reference, answer in cases:
            result = check_answer(reference, answer)[0]
            self.assertEqual(result["reason_code"], "conflicting_reference")
            self.assertEqual(len(result["evidence"]), 2)

    def test_different_conditional_scopes_can_coexist(self):
        reference = "Shipping is free if the basket exceeds 50 dollars. Shipping is not free if the basket is below 50 dollars."
        self.assertEqual(self.verdict(reference, "Shipping is free if the basket exceeds 50 dollars."), "supported")

    def test_unknown_domain_and_no_evidence(self):
        self.assertEqual(self.verdict("Helium is an element.", "Helium is an element."), "supported")
        result = check_answer("Helium is an element.", "Gift wrapping is available.")[0]
        self.assertEqual(result["verdict"], "not_supported")
        self.assertIsNone(result["evidence"])

    def test_question_is_not_an_assertion(self):
        self.assertEqual(self.verdict("Shipping is free.", "Shipping is free?"), "uncertain")
        self.assertEqual(self.verdict("Shipping is free?", "Shipping is free."), "uncertain")

    def test_thousands_separators_are_not_partially_parsed(self):
        self.assertEqual(self.verdict("Retention lasts 1,000 days.", "Retention lasts 1,000 hours."), "uncertain")

    def test_splitter_preserves_decimals_and_conjunctions(self):
        answer = "- Storage includes 1.5 GB.; Backups run daily and are encrypted.\n2. Support is available."
        self.assertEqual(len(split_claims(answer)), 3)
        self.assertIn("1.5", split_claims(answer)[0])

    def test_empty_input(self):
        for reference, answer in [("", "hello"), (POLICY, "  "), ("- ", "hello"), (POLICY, "- ")]:
            with self.subTest(reference=reference, answer=answer):
                with self.assertRaises(ValueError):
                    check_answer(reference, answer)

    def test_cli_json_exit_codes_and_errors(self):
        command = [sys.executable, "-m", "grounded", "--reference", "examples/policy.txt",
                   "--answer", "examples/mixed.txt"]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["summary"],
                         {"supported": 1, "contradicted": 1, "not_supported": 1, "uncertain": 1})
        strict = subprocess.run(command + ["--fail-on-unsupported"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(strict.returncode, 1)
        result = subprocess.run(command[:-1] + ["missing.txt"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_evaluation_counts_wrong_support_and_abstention(self):
        # Deliberately mismatched gold labels verify that evaluation exposes errors.
        cases = [
            {"id": "a", "domain": "test", "reference": "Shipping is free.",
             "answer": "Shipping is free.", "expected": "not_supported"},
            {"id": "b", "domain": "test", "reference": "Shipping is free.",
             "answer": "Shipping costs nothing.", "expected": "supported"},
        ]
        report = evaluate(cases)
        self.assertEqual(report["false_supports"], 1)
        self.assertEqual(report["correct"], 0)
        self.assertEqual(report["abstention_rate"], 0.5)
        self.assertEqual(len(report["errors"]), 2)

    def test_evaluation_reports_false_contradictions(self):
        report = evaluate([{"id": "error", "domain": "test", "reference": "Guests cannot export data.",
                            "answer": "Guests can export data.", "expected": "not_supported"}])
        self.assertEqual(report["false_contradictions"], 1)

    def test_document_manifest_cli(self):
        result = subprocess.run([sys.executable, "-m", "grounded.evaluate", "--documents",
                                 "evaluation/validation-documents.json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["cases"], 20)
        self.assertEqual(len(report["domains"]), 5)

    def test_evaluation_fixture_is_valid_and_has_multiple_domains(self):
        cases = json.loads((ROOT / "evaluation/cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertGreaterEqual(len({c["domain"] for c in cases}), 4)
        report = evaluate(cases)
        self.assertEqual(report["cases"], len(cases))
        # No accuracy threshold: the evaluation must retain and report limitations.
        self.assertEqual(report["correct"] + len(report["errors"]), len(cases))


if __name__ == "__main__":
    unittest.main()
