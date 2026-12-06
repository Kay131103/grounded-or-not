"""Backend contract tests run without torch, transformers, downloads, or network."""

from pathlib import Path
import tempfile
import unittest

from grounded.semantic import LocalNLI


class FakeNLI(LocalNLI):
    def __init__(self, scores, limit=512):
        self.scores = scores
        self.limit = limit
        self.calls = 0

    def fits(self, premise, claim):
        return len((premise + " " + claim).split()) <= self.limit

    def score_pairs(self, pairs):
        self.calls += 1
        return [self.scores[min(i, len(self.scores) - 1)] for i in range(len(pairs))]


SUPPORT = {"entailment": 0.98, "contradiction": 0.01, "neutral": 0.01}
CONTRADICT = {"entailment": 0.01, "contradiction": 0.98, "neutral": 0.01}
NEUTRAL = {"entailment": 0.01, "contradiction": 0.01, "neutral": 0.98}


class SemanticTests(unittest.TestCase):
    def test_missing_model_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "download_model"):
                LocalNLI(Path(directory))

    def test_reconsiders_unresolved_paraphrase_with_original_evidence(self):
        engine = FakeNLI([SUPPORT])
        reference = "Breakfast is included in the room price."
        result = engine.check(reference, "Breakfast has no extra charge.")[0]
        self.assertEqual(result["verdict"], "supported")
        self.assertEqual(result["reason_code"], "local_entailment")
        self.assertEqual(result["evidence"], [{"text": reference, "statement": 1}])
        self.assertIn("not calibrated", result["semantic"]["note"])

    def test_deterministic_errors_cannot_be_overridden(self):
        engine = FakeNLI([SUPPORT])
        for reference, answer in [
            ("Guests cannot export records.", "Guests can export records."),
            ("Customers can cancel unless an invoice is overdue.", "Customers can cancel."),
            ("Admins approve records.", "Guests approve records."),
        ]:
            with self.subTest(answer=answer):
                self.assertNotEqual(engine.check(reference, answer)[0]["verdict"], "supported")
        self.assertEqual(engine.calls, 0)

    def test_unmatched_number_vetoes_model_support(self):
        engine = FakeNLI([SUPPORT])
        result = engine.check("Dispatch takes 2 days.", "We ship everything in 9 days.")[0]
        self.assertEqual(result["reason_code"], "semantic_guard")
        self.assertEqual(result["verdict"], "uncertain")

    def test_low_scores_abstain(self):
        engine = FakeNLI([{"entailment": 0.6, "contradiction": 0.2, "neutral": 0.2}])
        self.assertEqual(engine.check("Breakfast is included.", "Breakfast costs nothing.")[0]["verdict"], "uncertain")

    def test_neutral_is_not_a_contradiction(self):
        engine = FakeNLI([NEUTRAL])
        self.assertEqual(engine.check("Breakfast is included.", "Parking is free.")[0]["verdict"], "not_supported")

    def test_unmentioned_action_is_not_a_model_only_contradiction(self):
        engine = FakeNLI([CONTRADICT])
        result = engine.check("Managers approve records.", "Managers deliver records.")[0]
        self.assertEqual(result["verdict"], "not_supported")
        self.assertEqual(result["reason_code"], "unanchored_contradiction")

    def test_action_guard_does_not_block_semantic_support(self):
        engine = FakeNLI([SUPPORT])
        result = engine.check("Couriers transport parcels.", "Couriers deliver parcels.")[0]
        self.assertEqual(result["verdict"], "supported")

    def test_explicit_action_negation_remains_contradicted(self):
        engine = FakeNLI([SUPPORT])
        result = engine.check("Managers do not deliver records.", "Managers deliver records.")[0]
        self.assertEqual(result["verdict"], "contradicted")
        self.assertEqual(engine.calls, 0)

    def test_unrelated_sentences_and_headings_are_not_candidates(self):
        engine = FakeNLI([NEUTRAL])
        windows, complete = engine.windows("Hotel policy\nBreakfast is included. Pets are prohibited.", "Parking is free.")
        self.assertTrue(complete)
        self.assertEqual(len(windows), 1)

    def test_passage_contradiction_requires_document_corroboration(self):
        engine = FakeNLI([NEUTRAL, CONTRADICT])
        result = engine.check("Breakfast is included. Breakfast service starts early.", "Breakfast costs nothing.")[0]
        self.assertNotEqual(result["verdict"], "contradicted")

    def test_pronoun_passage_preserves_antecedent(self):
        engine = FakeNLI([SUPPORT])
        windows, _ = engine.windows("A recovery link expires quickly. It can be used once.", "A link can only be used once.")
        relevant = [w for w in windows if "It can" in w["text"]]
        self.assertEqual(relevant[0]["statements"], [1, 2])

    def test_past_tense_guard_does_not_treat_adjective_as_verb(self):
        self.assertIsNone(LocalNLI.support_guard("A pass permits unlimited travel.", "A pass has no travel limit."))

    def test_adjacent_passage_retains_context_without_duplicates(self):
        engine = FakeNLI([SUPPORT])
        windows, _ = engine.windows("Service terms\nRepairs have a warranty. Accidental damage is excluded. Contact support for help.",
                                    "The warranty excludes accidental damage.")
        self.assertTrue(any(w["statements"] == [2, 3] for w in windows))
        indices = [tuple(w["statements"]) for w in windows]
        self.assertEqual(len(indices), len(set(indices)))

    def test_conflicting_windows_abstain(self):
        engine = FakeNLI([SUPPORT, CONTRADICT], limit=8)
        result = engine.check("Breakfast costs nothing at all. Breakfast costs extra money here.", "Breakfast is free.")[0]
        self.assertEqual(result["reason_code"], "semantic_conflict")
        self.assertEqual(len(result["evidence"]), 2)

    def test_oversized_context_is_not_silently_truncated(self):
        engine = FakeNLI([SUPPORT], limit=5)
        result = engine.check("Breakfast is included for every registered guest.", "Breakfast costs nothing.")[0]
        self.assertEqual(result["reason_code"], "incomplete_context")
        self.assertEqual(engine.calls, 0)

    def test_conditional_negation_and_tense_guard(self):
        engine = FakeNLI([SUPPORT])
        for reference, answer in [
            ("Backups run daily and are encrypted if premium is active.", "Backups are encrypted."),
            ("Managers do not approve invoices and delete records.", "Managers delete records."),
            ("Managers approved invoices.", "Managers approve invoices."),
            ("Managers will approve invoices.", "Managers approve invoices."),
        ]:
            with self.subTest(reference=reference):
                self.assertEqual(engine.check(reference, answer)[0]["verdict"], "uncertain")

    def test_too_many_windows_abstains_without_partial_inference(self):
        engine = FakeNLI([SUPPORT], limit=6)
        reference = " ".join(f"Policy item {i} applies." for i in range(20))
        result = engine.check(reference, "Parking free.")[0]
        self.assertEqual(result["reason_code"], "incomplete_context")
        self.assertEqual(engine.calls, 0)


if __name__ == "__main__":
    unittest.main()
