"""Optional local NLI fallback. No network requests or remote code at inference.

Model scores are not calibrated correctness probabilities. Deterministic scope,
quantity, and role failures are retained; only unresolved wording is reconsidered.
"""

from functools import lru_cache
import re

from .checker import analyze, canonicalize, check_answer, split_claims, tokens
from .download_model import DEFAULT_DIRECTORY, MODEL_ID, REVISION
from .language import PARTICIPLES, PRESENT, parse_frame


class LocalNLI:
    def __init__(self, directory=DEFAULT_DIRECTORY):
        if not (directory / "model.safetensors").is_file():
            raise RuntimeError("Local model is missing. Run python -m grounded.download_model first.")
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as error:
            raise RuntimeError("Install optional dependencies: python -m pip install -r requirements-semantic.txt") from error
        self.torch = torch
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.tokenizer = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            str(directory), local_files_only=True, trust_remote_code=False, use_safetensors=True,
        ).eval()
        self.labels = [self.model.config.id2label[i].lower() for i in range(3)]
        if set(self.labels) != {"entailment", "contradiction", "neutral"}:
            raise RuntimeError("Unexpected model labels; refusing to guess their order.")

    def fits(self, premise: str, claim: str) -> bool:
        return len(self.tokenizer(premise, claim, truncation=False)["input_ids"]) <= 512

    def score_pairs(self, pairs: list[tuple[str, str]]) -> list[dict]:
        """Score complete pairs; never silently truncate a reference or claim."""
        if any(not self.fits(premise, claim) for premise, claim in pairs):
            raise ValueError("A premise/claim pair exceeds the model context window.")
        scores = []
        for offset in range(0, len(pairs), 4):
            batch = pairs[offset:offset + 4]
            encoded = self.tokenizer([p for p, _ in batch], [c for _, c in batch],
                                     padding=True, truncation=False, return_tensors="pt")
            with self.torch.inference_mode():
                probabilities = self.model(**encoded).logits.softmax(dim=-1).tolist()
            scores.extend(dict(zip(self.labels, values)) for values in probabilities)
        return scores

    def windows(self, reference: str, claim: str) -> tuple[list[dict], bool]:
        statements = split_claims(reference)
        if self.fits(reference, claim):
            windows = [{"text": reference, "statements": list(range(1, len(statements) + 1)), "kind": "document"}]
            if len(statements) > 1:
                ranked = sorted(range(len(statements)), key=lambda i: (-len(tokens(claim) & tokens(statements[i])), i))
                seen = {tuple(range(1, len(statements) + 1))}
                for i in ranked[:8]:
                    # Headings and unrelated sentences are not competing evidence.
                    if not statements[i].endswith((".", "!")) or not (tokens(claim) & tokens(statements[i])):
                        continue
                    start = i - 1 if i and re.match(r"^(?:it|they|this|these|those|such)\b", statements[i], re.I) else i
                    starts = [start]
                    if i and statements[i - 1].endswith((".", "!")):
                        starts.append(i - 1)
                    for beginning in starts:
                        numbers = tuple(range(beginning + 1, i + 2))
                        if numbers not in seen:
                            windows.append({"text": " ".join(statements[beginning:i + 1]),
                                            "statements": list(numbers), "kind": "passage"})
                            seen.add(numbers)
            return windows, True
        # Keep adjacent statements together; oversized statements are not cut.
        windows, current, numbers = [], [], []
        complete = True
        for number, statement in enumerate(statements, 1):
            if not self.fits(statement, claim):
                complete = False
                continue
            if current and not self.fits(" ".join(current + [statement]), claim):
                windows.append({"text": " ".join(current), "statements": numbers, "kind": "chunk"})
                current, numbers = [], []
            current.append(statement)
            numbers.append(number)
        if current:
            windows.append({"text": " ".join(current), "statements": numbers, "kind": "chunk"})
        # Bound CPU work. Partial documents never receive a semantic verdict.
        if len(windows) > 16:
            return [], False
        return windows, complete

    @staticmethod
    def support_guard(premise: str, claim: str) -> str | None:
        """Veto known NLI failure modes; this does not establish entailment."""
        claim_fact = analyze(claim)
        for statement in split_claims(premise):
            fact = analyze(statement)
            condition = lambda text: re.sub(r"\s+(?:it|them)$", "", text)
            if fact.condition and condition(fact.condition) != condition(claim_fact.condition):
                return "The candidate evidence has a condition that is not preserved verbatim in the claim."
            if fact.negated and fact.complex_scope:
                return "The candidate evidence combines negation with complex logical scope."
            # Distinguish simple past/future from present statements. Do not
            # mistake 'are approved' (present passive) for 'approved' (past).
            past = re.match(r"^(.+?) (" + "|".join(PARTICIPLES) + r") (.+)$", fact.body)
            if (past and not re.search(r"\b(?:is|are|be|can|must|should|may)\b", past[1])
                    and not any(word in PRESENT for word in past[1].split())):
                if past[2] not in claim_fact.body.split():
                    return "The candidate evidence uses past tense that the claim does not preserve."
            if "will " in fact.body and "will " not in claim_fact.body:
                return "The candidate evidence uses future tense that the claim does not preserve."
        reference_numbers = set(re.findall(r"\d+(?:\.\d+)?", canonicalize(premise)))
        claim_numbers = set(re.findall(r"\d+(?:\.\d+)?", canonicalize(claim)))
        if claim_numbers - reference_numbers:
            return "The claim introduces a number absent from the supporting passage."
        return None

    def reconsider(self, reference: str, result: dict) -> dict:
        if "components" in result:
            components = [self.reconsider(reference, child) for child in result["components"]]
            verdict = next((v for v in ("contradicted", "not_supported", "uncertain")
                            if any(c["verdict"] == v for c in components)), "supported")
            evidence = [{"text": text, "statement": number} for text, number in dict.fromkeys(
                (e["text"], e["statement"]) for c in components for e in c["evidence"] or [])] or None
            return dict(result, components=components, verdict=verdict, evidence=evidence)
        eligible = {"unresolved_wording", "no_evidence", "unmentioned_action"}
        if result["reason_code"] not in eligible:
            return result
        windows, complete = self.windows(reference, result["claim"])
        if not complete or not windows:
            return dict(result, verdict="uncertain", reason_code="incomplete_context",
                        reason="The full document could not be evaluated within the local model limits.")
        scores = self.score_pairs([(window["text"], result["claim"]) for window in windows])
        raw_supports = [i for i, score in enumerate(scores) if score["entailment"] >= 0.95]
        vetoes = {i: self.support_guard(windows[i]["text"], result["claim"]) for i in raw_supports}
        supports = [i for i in raw_supports if vetoes[i] is None]
        contradictions = [i for i, score in enumerate(scores) if score["contradiction"] >= 0.95
                          and (windows[i]["kind"] != "passage" or scores[0]["contradiction"] >= 0.90)]
        if result["reason_code"] == "no_evidence":
            contradictions = []
        if supports and contradictions:
            verdict, code, reason, selected = "uncertain", "semantic_conflict", "Different reference windows yield conflicting model judgments.", supports + contradictions
        elif supports:
            verdict, code, reason = "supported", "local_entailment", "The local NLI model judges the quoted context to support the claim; this is a model judgment, not a formal proof."
            selected = supports
        elif contradictions:
            claim_frame = parse_frame(analyze(result["claim"]).skeleton)
            action_mentioned = (not claim_frame or re.search(
                r"\b" + re.escape(claim_frame.predicate.rstrip("e")) + r"\w*\b", canonicalize(reference)))
            if not action_mentioned:
                verdict, code, reason = "not_supported", "unanchored_contradiction", "The model predicts a contradiction, but the reference does not explicitly mention the asserted action; the claim remains unsupported."
            else:
                verdict, code, reason = "contradicted", "local_contradiction", "The local NLI model judges the claim incompatible with the quoted context."
            selected = contradictions
        elif raw_supports:
            verdict, code, reason, selected = "uncertain", "semantic_guard", next(v for v in vetoes.values() if v), raw_supports
        elif all(score["neutral"] >= 0.90 for score in scores):
            verdict, code, reason, selected = "not_supported", "local_neutral", "The local NLI model finds no entailment or contradiction in the evaluated reference windows.", list(range(len(windows)))
        else:
            verdict, code, reason, selected = "uncertain", "local_abstention", "The local model does not meet the configured decision threshold.", list(range(len(windows)))
            if result["reason_code"] == "no_evidence":
                return result
        statements = split_claims(reference)
        indices = sorted({n for i in selected for n in windows[i]["statements"]})
        evidence = [{"text": statements[i - 1], "statement": i} for i in indices]
        return dict(result, verdict=verdict, reason_code=code, reason=reason, evidence=evidence,
                    semantic={"model": MODEL_ID, "revision": REVISION,
                              "scores": scores, "windows": windows,
                              "note": "Model scores are not calibrated correctness probabilities."})

    def check(self, reference: str, answer: str) -> list[dict]:
        return [self.reconsider(reference, result) for result in check_answer(reference, answer)]


@lru_cache(maxsize=1)
def get_engine() -> LocalNLI:
    return LocalNLI()
