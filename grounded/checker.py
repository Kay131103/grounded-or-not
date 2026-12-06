"""Conservative lexical entailment: retrieval is never used as proof."""

from dataclasses import dataclass
from decimal import Decimal
import re


STATUSES = ("supported", "contradicted", "not_supported", "uncertain")


def normalize(text: str) -> str:
    text = text.casefold().replace("–", "-").replace("—", "-").replace("’", "'")
    return re.sub(r"\s+", " ", text).strip().rstrip(".!?")


def split_claims(text: str) -> list[str]:
    """Split sentence boundaries and bullets, retaining conjunctions and scope."""
    claims = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)", "", line).strip()
        for part in re.split(r"(?<=[.!?])\s+|;\s*", line):
            if part.strip():
                claims.append(part.strip())
    return claims


def canonicalize(text: str) -> str:
    """Small phrase equivalences; keep word order and unrecognized modifiers."""
    s = normalize(text)
    replacements = (
        (r"\bcannot\b|\bcan't\b", "can not"),
        (r"\bmustn't\b", "must not"),
        (r"\bisn't\b", "is not"),
        (r"\baren't\b", "are not"),
        (r"\bdoesn't\b", "does not"),
        (r"\bdon't\b", "do not"),
        (r"\b(?:is|are) (?:permitted|allowed) to\b", "can"),
        (r"\b(?:is|are) not (?:permitted|allowed) to\b", "can not"),
        (r"\b(?:is|are) (?:required|obliged) to\b", "must"),
        (r"\b(?:is|are) mandatory\b", "is required"),
        (r"\b(?:is|are) optional\b", "is not required"),
        (r"\b(?:is|are) not required\b", "is not required"),
        (r"\b(?:is|are) required\b", "is required"),
        (r"\b(?:at most|no more than)\b", "at_most"),
        (r"\b(?:at least|no fewer than)\b", "at_least"),
    )
    for pattern, replacement in replacements:
        s = re.sub(pattern, replacement, s)
    # In this customer-support setting 'you' refers to a customer, not an admin.
    s = re.sub(r"^(?:you|customers) may\b", "customer can", s)
    s = re.sub(r"^(?:you|customers)\b", "customer", s)
    for word, number in {"one": "1", "two": "2", "three": "3", "four": "4",
                         "five": "5", "six": "6", "seven": "7", "eight": "8",
                         "nine": "9", "ten": "10"}.items():
        s = re.sub(rf"\b{word}\b(?= (?:business days?|days?|hours?|minutes?|weeks?|months?|years?|files?|devices?|attempts?)\b)", number, s)
    return s


# No policy topic names: these quantities can describe any subject.
QUANTITY = re.compile(
    r"(?<![\w.,-])(?P<bound>within |at_most |at_least |exactly )?"
    r"(?P<low>\d+(?:\.\d+)?)(?:\s*-\s*(?P<high>\d+(?:\.\d+)?))?"
    r"\s+(?P<unit>business days?|days?|hours?|minutes?|weeks?|months?|years?|"
    r"gb|mb|files?|devices?|attempts?|seats?|credits?|percent)\b"
)
CONDITION = re.compile(r"\s+(?=(?:only if|only when|if|unless|provided that|after|before)\b)")


@dataclass(frozen=True)
class Quantity:
    low: Decimal
    high: Decimal | None
    unit: str
    bound: str


@dataclass(frozen=True)
class Statement:
    canonical: str
    body: str
    condition: str
    skeleton: str
    quantities: tuple[Quantity, ...]
    positive: str
    negated: bool
    complex_scope: bool


def analyze(text: str) -> Statement:
    canonical = canonicalize(text)
    pieces = CONDITION.split(canonical, maxsplit=1)
    body, condition = pieces[0], pieces[1] if len(pieces) > 1 else ""
    quantities = []

    def quantity(match: re.Match) -> str:
        unit = match["unit"].removesuffix("s")
        factor = {"minute": Decimal(1), "hour": Decimal(60),
                  "day": Decimal(1440), "week": Decimal(10080)}.get(unit, Decimal(1))
        if unit in {"minute", "hour", "day", "week"}:
            unit = "minute"
        lo = Decimal(match["low"]) * factor
        hi = Decimal(match["high"]) * factor if match["high"] else lo
        bound = (match["bound"] or "exact").strip()
        if bound == "exactly":
            bound = "exact"
        if bound in {"within", "at_most"}:
            lo = Decimal(0)
        elif bound == "at_least":
            hi = None
        quantities.append(Quantity(lo, hi, unit, bound))
        return f"<quantity{len(quantities)}>"

    skeleton = QUANTITY.sub(quantity, body)
    positive = re.sub(r"\bdo not\s+", "", skeleton)
    positive = re.sub(r"\bnot\s+", "", positive)
    negated = bool(re.search(r"\bnot\b", skeleton))
    complex_scope = bool(re.search(r"\b(?:and|or|either|neither|never|always|only|all|some)\b", body))
    return Statement(canonical, body, condition, skeleton, tuple(quantities), positive, negated, complex_scope)


def compare(claim: Statement, reference: Statement) -> tuple[str, str, str] | None:
    """Return a proof/abstention for aligned statements, else no comparison."""
    if claim.canonical == reference.canonical:
        return "supported", "equivalent_statement", "All words, quantities, and conditions match after documented normalization."
    if claim.condition != reference.condition:
        if claim.body == reference.body or claim.skeleton == reference.skeleton:
            if reference.condition and not claim.condition:
                return "not_supported", "missing_condition", f"The answer omits the reference condition: {reference.condition}."
            return "uncertain", "different_conditions", "The statements have different conditions; their scopes cannot be aligned safely."
        return None
    if claim.positive == reference.positive and claim.negated != reference.negated:
        if claim.quantities != reference.quantities or claim.complex_scope or reference.complex_scope:
            return "uncertain", "complex_negation", "Negation changes, but quantities or logical scope prevent a safe contradiction verdict."
        return "contradicted", "opposite_polarity", "The same statement is explicitly affirmed in one text and negated in the other."
    if claim.skeleton != reference.skeleton or not claim.quantities:
        return None
    if claim.negated or reference.negated or claim.complex_scope or reference.complex_scope:
        return "uncertain", "complex_quantity_scope", "Quantities differ inside a statement with negation or complex scope."
    if any(c.unit != r.unit for c, r in zip(claim.quantities, reference.quantities)):
        return "uncertain", "incomparable_units", "The units differ (for example calendar days versus business days)."
    if claim.quantities == reference.quantities:
        return "supported", "equivalent_quantities", "The statement and conditions match; its quantities are equivalent after unit conversion."
    if re.search(r"\b(?:can|may|must|should)\b", claim.body):
        return "uncertain", "modal_quantity", "Different quantities in a permission or obligation are not automatically incompatible."
    disjoint = any((c.high is not None and c.high < r.low) or
                   (r.high is not None and r.high < c.low)
                   for c, r in zip(claim.quantities, reference.quantities))
    if disjoint:
        return "contradicted", "incompatible_quantity", "The aligned statements give non-overlapping quantities."
    return "uncertain", "overlapping_bounds", "The numerical bounds overlap; whether one entails the other depends on the meaning of the rule."


def tokens(text: str) -> set[str]:
    stop = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "can", "may", "customer",
            "within", "not", "must", "be", "in", "for", "after", "before", "if", "unless"}
    # Light stemming is retrieval-only. It must never participate in proof.
    words = {t for t in re.findall(r"[a-z]+", canonicalize(text)) if t not in stop}
    return {word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words}


def check_answer(reference: str, answer: str) -> list[dict]:
    """Check sentence-like claims. 'uncertain' explicitly means engine abstention."""
    sentences, claims = split_claims(reference), split_claims(answer)
    if not sentences or not claims:
        raise ValueError("Reference and answer must both contain text.")
    analyzed = [analyze(sentence) for sentence in sentences]
    results = []
    for claim_text in claims:
        claim = analyze(claim_text)
        if claim_text.endswith("?"):
            results.append({"claim": claim_text, "verdict": "uncertain", "reason_code": "question",
                            "reason": "This is a question, not an asserted fact.", "evidence": None})
            continue
        compared = [(i, verdict) for i, fact in enumerate(analyzed)
                    if not sentences[i].endswith("?") and (verdict := compare(claim, fact)) is not None]
        supported = [(i, v) for i, v in compared if v[0] == "supported"]
        contradicted = [(i, v) for i, v in compared if v[0] == "contradicted"]
        if supported and contradicted:
            verdict, code, reason = "uncertain", "conflicting_reference", "The reference both supports and contradicts this claim."
            indices = sorted({i for i, _ in supported + contradicted})
        elif supported or contradicted:
            chosen = supported or contradicted
            verdict, code, reason = chosen[0][1]
            indices = [i for i, _ in chosen]
        elif compared:
            verdict, code, reason = compared[0][1]
            indices = [i for i, _ in compared]
        else:
            claim_tokens = tokens(claim_text)
            ranked = sorted(((len(claim_tokens & tokens(s)) / max(1, len(claim_tokens | tokens(s))), i)
                             for i, s in enumerate(sentences)), key=lambda item: (-item[0], item[1]))
            score, _ = ranked[0]
            if score > 0:
                verdict, code, reason = "uncertain", "unresolved_wording", "Related evidence was retrieved, but word overlap does not prove or disprove this claim."
                indices = [i for value, i in ranked[:2] if value > 0]
            else:
                verdict, code, reason = "not_supported", "no_evidence", "No lexical evidence was found in the reference; this is not a claim of real-world falsity."
                indices = []
        evidence = [{"text": sentences[i], "statement": i + 1} for i in indices] or None
        results.append({"claim": claim_text, "verdict": verdict, "reason_code": code,
                        "reason": reason, "evidence": evidence})
    return results
