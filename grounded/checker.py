"""Evidence retrieval is separate from proof: overlap never establishes support."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Fact:
    topic: str
    value: str
    conditions: tuple[str, ...] = ()


def normalize(text: str) -> str:
    text = text.casefold().replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip().rstrip(".!?")


def split_claims(text: str) -> list[str]:
    """Keep conjunctions intact rather than silently losing their conditions."""
    claims = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)", "", line).strip()
        for part in re.split(r"(?<=[.!?])\s+|;\s*", line):
            if part.strip():
                claims.append(part.strip())
    return claims


def parse_fact(text: str) -> Fact | None:
    """Full matches only: an unparsed modifier must never disappear from a proof.

    This intentionally small grammar covers the example policy domain. An
    arbitrary document still works for exact textual matches and evidence lookup.
    """
    s = normalize(text)
    match = re.fullmatch(
        r"(?:customers (?:may|can)|you (?:may|can)) return "
        r"(?:(unused|used) )?items (within|after) (\d+) days(?: of delivery)?", s
    )
    if match:
        condition, relation, days = match.groups()
        # Time origin is material; do not invent delivery when it is absent.
        origin = "delivery" if s.endswith("of delivery") else "unspecified origin"
        return Fact("returns", f"{relation}:{int(days)}:{origin}", (condition,) if condition else ())

    match = re.fullmatch(r"(?:a )?receipt (or|and) (?:an? )?order number is required", s)
    if match:
        return Fact("proof", match.group(1))

    match = re.fullmatch(
        r"refunds (?:go to|are issued to) (?:the |your )?"
        r"(original payment method|store credit)"
        r"(?: within (\d+(?:-\d+)?) (business days|days|hours)( after inspection)?)?", s
    )
    if match:
        payment, duration, unit, inspection = match.groups()
        if duration:
            return Fact("refund", f"{payment}|{duration} {unit}", ("after inspection",) if inspection else ())
        return Fact("refund_method", payment)

    match = re.fullmatch(
        r"refunds (?:arrive|are issued) within (\d+(?:-\d+)?) (business days|days|hours)( after inspection)?", s
    )
    if match:
        duration, unit, inspection = match.groups()
        return Fact("refund_time", f"{duration} {unit}", ("after inspection",) if inspection else ())

    match = re.fullmatch(r"customers (always )?pay return shipping(?: unless (?:the )?item arrived damaged)?", s)
    if match and not (match.group(1) and "unless" in s):
        return Fact("shipping", "customer", ("unless damaged",) if "unless" in s else ())
    if s in {"return shipping is free", "return shipping is always free"}:
        return Fact("shipping", "free")
    if s in {"clearance items cannot be returned", "clearance items are not returnable"}:
        return Fact("clearance", "no")
    if s in {"clearance items can be returned", "clearance items are returnable"}:
        return Fact("clearance", "yes")
    return None


def projections(fact: Fact) -> list[Fact]:
    if fact.topic == "refund":
        method, duration = fact.value.split("|")
        return [fact, Fact("refund_method", method), Fact("refund_time", duration, fact.conditions)]
    return [fact]


def compare(claim: Fact, evidence: Fact) -> tuple[str, str, str]:
    if claim.value != evidence.value:
        # Different deadlines/units are not necessarily logically incompatible.
        if claim.topic == "returns":
            c_relation, c_days, c_origin = claim.value.split(":")
            e_relation, e_days, e_origin = evidence.value.split(":")
            if c_origin != e_origin:
                return "not_supported", "missing_context", "The return time origin differs or is unspecified."
            if e_relation == "within" and int(c_days) > int(e_days):
                return "contradicted", "conflicting_value", "The claim permits returns beyond the policy's return window."
            return "not_supported", "unresolved_scope", "The return windows differ; the checker cannot establish this wording."
        if claim.topic in {"refund_time", "refund"}:
            if claim.topic == "refund" and claim.value.split("|")[0] != evidence.value.split("|")[0]:
                return "contradicted", "conflicting_value", "The claimed refund method differs from the reference."
            return "not_supported", "different_timeframe", "The stated refund details differ; timing differences alone are not proof of a contradiction."
        return "contradicted", "conflicting_value", "The claim gives a value or requirement incompatible with the reference."
    if claim.conditions != evidence.conditions:
        if claim.topic == "returns" and claim.conditions == ("used",) and evidence.conditions == ("unused",):
            return "contradicted", "conflicting_condition", "The reference permits unused items; the claim says used items."
        return "not_supported", "condition_mismatch", "The claim omits or changes a material condition: " + ", ".join(evidence.conditions or ("none stated",)) + "."
    return "supported", "matching_fact", "The fact and its conditions match the reference."


def tokens(text: str) -> set[str]:
    stop = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "can", "may", "you", "within"}
    return set(re.findall(r"[a-z0-9]+", normalize(text))) - stop


def check_answer(reference: str, answer: str) -> list[dict]:
    """Return claim verdicts. 'not_supported' is an abstention, not a falsehood.

    Evidence indices are 1-based positions in the split reference, including
    headings. Contradictory parsed reference facts cause abstention.
    """
    if not reference.strip() or not answer.strip():
        raise ValueError("Reference and answer must both contain text.")
    sentences = split_claims(reference)
    claims = split_claims(answer)
    if not sentences or not claims:
        raise ValueError("Reference and answer must contain at least one statement.")
    facts = [(i, sentence, fact) for i, sentence in enumerate(sentences, 1)
             if (fact := parse_fact(sentence)) is not None]
    results = []
    for claim_text in claims:
        claim = parse_fact(claim_text)
        candidates = [(i, sentence, projected) for i, sentence, fact in facts
                      for projected in projections(fact) if claim and projected.topic == claim.topic]
        exact = [(i, sentence) for i, sentence in enumerate(sentences, 1)
                 if normalize(sentence) == normalize(claim_text)]
        if candidates:
            comparisons = [(i, sentence, compare(claim, fact)) for i, sentence, fact in candidates]
            signatures = {(fact.value, fact.conditions) for _, _, fact in candidates}
            if len(signatures) > 1:
                verdict, code, reason = "not_supported", "ambiguous_reference", "The reference contains differing statements on this topic; resolve them before relying on this claim."
                evidence = [{"text": s, "statement": i} for i, s, _ in candidates]
            else:
                i, sentence, (verdict, code, reason) = comparisons[0]
                evidence = [{"text": sentence, "statement": i}]
        elif exact:
            verdict, code, reason = "supported", "exact_match", "The claim appears verbatim in the reference (ignoring case and final punctuation)."
            evidence = [{"text": sentence, "statement": i} for i, sentence in exact]
        else:
            ranked = sorted(((len(tokens(claim_text) & tokens(s)), i, s)
                             for i, s in enumerate(sentences, 1)), reverse=True)
            overlap, i, sentence = ranked[0]
            related = overlap >= 2
            verdict = "not_supported"
            code = "uninterpreted_claim" if related else "no_evidence"
            reason = ("Related text exists, but this wording is outside the checker's supported grammar."
                      if related else "No sufficiently related reference statement was found.")
            evidence = [{"text": sentence, "statement": i}] if related else None
        results.append({"claim": claim_text, "verdict": verdict, "reason_code": code,
                        "reason": reason, "evidence": evidence})
    return results
