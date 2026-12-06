"""Conservative lexical entailment: retrieval is never used as proof."""

from dataclasses import dataclass
from decimal import Decimal
import re

from .language import conjunction_parts, frame_relation, parse_frame


STATUSES = ("supported", "contradicted", "not_supported", "uncertain")
COUNT_UNIT_PATTERN = (r"people|persons?|photographs?|questions?|guests?|tickets?|items?|records?|"
                      r"submissions?|attachments?|files?|devices?|attempts?|seats?|pages?|requests?")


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
    # Bounded identification phrases, not a global ID/document synonym.
    s = re.sub(r"\bphoto id\b", "photo identification", s)
    s = re.sub(r"\bshow (?=(?:photo )?identification\b)", "present ", s)
    if re.search(r"\bpresent (?:photo )?identification\b", s):
        s = re.sub(r"\bwhen collecting (?:equipment|items|devices)$", "at collection", s)
    # Bare $ remains an unspecified dollar currency; it is NOT assumed to be USD.
    for symbol, unit in (("$", "dollars"), ("€", "euros"), ("£", "pounds"), ("₹", "rupees")):
        s = re.sub(rf"(?<![\w]){re.escape(symbol)}\s*(\d+(?:\.\d+)?)(?![\d,]|\.\d)",
                   rf"\1 {unit}", s)
    for frequency, unit in {"daily": "day", "weekly": "week", "monthly": "month",
                            "yearly": "year", "annually": "year"}.items():
        # Temporal adverbs only; do not rewrite 'a monthly invoice'.
        s = re.sub(rf"\b{frequency}$", f"every 1 {unit}", s)
    s = re.sub(r"\b(?:each|every) (day|week|month|year)\b", r"every 1 \1", s)
    # In this customer-support setting 'you' refers to a customer, not an admin.
    s = re.sub(r"^(?:you|customers) may\b", "customer can", s)
    s = re.sub(r"^(?:you|customers)\b", "customer", s)
    for word, number in {"one": "1", "two": "2", "three": "3", "four": "4",
                         "five": "5", "six": "6", "seven": "7", "eight": "8",
                         "nine": "9", "ten": "10"}.items():
        s = re.sub(rf"\b{word}\b(?= (?:business days?|days?|hours?|minutes?|weeks?|months?|years?|{COUNT_UNIT_PATTERN}|dollars?|euros?|pounds?|rupees?)\b)", number, s)
    return s


# No policy topic names: these quantities can describe any subject.
QUANTITY = re.compile(
    r"(?<![\w.,-])(?P<bound>within |at_most |at_least |exactly )?"
    r"(?P<low>\d+(?:\.\d+)?)(?:\s*-\s*(?P<high>\d+(?:\.\d+)?))?"
    r"\s+(?P<unit>business days?|days?|hours?|minutes?|weeks?|months?|years?|"
    r"gb|mb|credits?|percent|" + COUNT_UNIT_PATTERN + r"|"
    r"dollars?|euros?|pounds?|rupees?|usd|eur|gbp|inr)\b"
)
CONDITION = re.compile(r"\s+(?=(?:only if|only when|if|when|unless|provided that|after|before)\b)")


@dataclass(frozen=True)
class Quantity:
    low: Decimal
    high: Decimal | None
    unit: str
    bound: str
    source_unit: str = ""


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
        if unit == "people":
            unit = "person"
        # Fixed conversions: 1 week = 7 days, 1 month = 365/12 days, and
        # 1 year = 365 days, so 12 months equal exactly 1 year. Real months
        # vary; near-boundary comparisons still abstain rather than guess.
        factor = {"minute": Decimal(1), "hour": Decimal(60),
                  "day": Decimal(1440), "week": Decimal(10080),
                  "month": Decimal(43800), "year": Decimal(525600)}.get(unit, Decimal(1))
        if unit in {"minute", "hour", "day", "week", "month", "year"}:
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
        quantities.append(Quantity(lo, hi, unit, bound, match["unit"].removesuffix("s")))
        return f"<quantity{len(quantities)}>"

    skeleton = QUANTITY.sub(quantity, body)
    positive = re.sub(r"\bdo not\s+", "", skeleton)
    positive = re.sub(r"\bnot\s+", "", positive)
    negated = bool(re.search(r"\bnot\b", skeleton))
    complex_scope = bool(re.search(r"\b(?:and|or|either|neither|never|always|only|all|some)\b", body))
    return Statement(canonical, body, condition, skeleton, tuple(quantities), positive, negated, complex_scope)


def _same_values(a: tuple[Quantity, ...], b: tuple[Quantity, ...]) -> bool:
    """Compare quantities by value, ignoring the source unit of a conversion."""
    left = [(q.low, q.high, q.unit, q.bound) for q in a]
    right = [(q.low, q.high, q.unit, q.bound) for q in b]
    return left == right


def _frame(statement: Statement):
    # Leave unrecognized numeric formats (e.g. 1,000) uninterpreted, rather than
    # classifying their units as different noun objects.
    remainder = re.sub(r"<quantity\d+>", "", statement.skeleton)
    return None if re.search(r"\d", remainder) else parse_frame(statement.skeleton)


def compare(claim: Statement, reference: Statement) -> tuple[str, str, str] | None:
    """Return a proof/abstention for aligned statements, else no comparison."""
    if claim.canonical == reference.canonical:
        return "supported", "equivalent_statement", "All words, quantities, and conditions match after documented normalization."
    claim_frame, reference_frame = _frame(claim), _frame(reference)
    relation = frame_relation(claim_frame, reference_frame) if claim_frame and reference_frame else None
    same_roles = bool(claim_frame and reference_frame and claim_frame.roles() == reference_frame.roles())
    if claim.condition != reference.condition:
        if (claim.body == reference.body or claim.skeleton == reference.skeleton or same_roles
                or re.sub(r"\balways ", "", claim.body) == reference.body):
            if reference.condition and not claim.condition:
                return "not_supported", "missing_condition", f"The answer omits the reference condition: {reference.condition}."
            return "not_supported", "different_conditions", "The reference does not establish the answer's changed condition or time origin."
        return None
    # Preserve the charging basis: an equal amount per visit is not evidence for
    # the same amount per hour. Only compare otherwise identical statements.
    claim_rate = re.search(r"\bper ([a-z-]+)$", claim.skeleton)
    reference_rate = re.search(r"\bper ([a-z-]+)$", reference.skeleton)
    if (claim_rate and reference_rate and claim_rate[1] != reference_rate[1]
            and _same_values(claim.quantities, reference.quantities) and claim.quantities
            and claim.skeleton[:claim_rate.start()] == reference.skeleton[:reference_rate.start()]):
        return "not_supported", "changed_rate_basis", "The amount matches, but the answer changes what that amount is charged per."
    if relation and relation[0] != "supported":
        if relation[0] == "contradicted" and not _same_values(claim.quantities, reference.quantities):
            return "uncertain", "complex_negation", "Both negation and quantities differ; a contradiction is not established."
        return relation
    if relation and not claim.quantities and not reference.quantities:
        return relation
    if (re.sub(r"\band\b", "or", claim.body) == reference.body and " and " in claim.body
            and " or " in reference.body):
        return "not_supported", "strengthened_requirement", "The answer replaces alternatives with a combined requirement."
    if claim.positive == reference.positive and claim.negated != reference.negated:
        if not _same_values(claim.quantities, reference.quantities) or claim.complex_scope or reference.complex_scope:
            return "uncertain", "complex_negation", "Negation changes, but quantities or logical scope prevent a safe contradiction verdict."
        return "contradicted", "opposite_polarity", "The same statement is explicitly affirmed in one text and negated in the other."
    if (claim.skeleton != reference.skeleton and not same_roles) or not claim.quantities:
        return None
    if claim.negated or reference.negated or claim.complex_scope or reference.complex_scope:
        return "uncertain", "complex_quantity_scope", "Quantities differ inside a statement with negation or complex scope."
    if any(c.unit != r.unit for c, r in zip(claim.quantities, reference.quantities)):
        if any({c.unit, r.unit} == {"business day", "minute"} for c, r in zip(claim.quantities, reference.quantities)):
            return "not_supported", "calendar_business_days", "A business-day duration does not establish the same calendar-day duration."
        return "uncertain", "incomparable_units", "The units differ (for example calendar days versus business days)."
    if _same_values(claim.quantities, reference.quantities):
        return "supported", "equivalent_quantities", "The statement and conditions match; its quantities are equivalent after unit conversion."
    if re.search(r"\b(?:can|may|must|should)\b", claim.body):
        # In policy prose, 'Each <recipient> may ... N <countable items>' is
        # treated as a per-recipient allowance, not a statement of capability.
        # Do not apply this assumption to ordinary 'can' statements or durations.
        if (reference.body.startswith("each ") and " may " in reference.body
                and len(claim.quantities) == len(reference.quantities) == 1
                and reference.quantities[0].bound == "exact"
                and re.fullmatch(COUNT_UNIT_PATTERN, reference.quantities[0].unit)
                and reference.quantities[0].high is not None
                and claim.quantities[0].low > reference.quantities[0].high):
            return "contradicted", "exceeded_allowance", "The claim exceeds the policy's per-recipient item allowance."
        return "uncertain", "modal_quantity", "Different quantities in a permission or obligation are not automatically incompatible."
    # Direction of upper-bounded windows: a stricter reference bound entails a
    # weaker answer bound, while a stricter answer bound is not established.
    # ('within' and 'at_most' both carry an implicit lower bound of zero, so
    # their windows always overlap and can never be disjoint.)
    if (len(claim.quantities) == len(reference.quantities) and claim.quantities
            and all(c.bound in {"within", "at_most"} and r.bound in {"within", "at_most"}
                    for c, r in zip(claim.quantities, reference.quantities))):
        if all(r.high <= c.high for c, r in zip(claim.quantities, reference.quantities)):
            return "supported", "entailed_bound", "The reference's upper bound is stricter, so it entails the answer's."
        if all(c.high < r.high for c, r in zip(claim.quantities, reference.quantities)):
            return "not_supported", "narrower_bound", "The answer's upper bound is stricter than the reference's; the reference does not establish it."
    def _disjoint(claim_quantity: Quantity, reference_quantity: Quantity) -> bool:
        # Cross-unit conversions use approximate factors (a fixed 365/12-day
        # month, for example). Require a 3% margin before calling such
        # quantities non-overlapping, so '1 month' versus '30 days' abstains
        # instead of producing a false contradiction.
        margin = Decimal("0.97") if claim_quantity.source_unit != reference_quantity.source_unit else Decimal(1)
        return ((claim_quantity.high is not None and claim_quantity.high < reference_quantity.low * margin) or
                (reference_quantity.high is not None and reference_quantity.high < claim_quantity.low * margin))

    disjoint = any(_disjoint(c, r) for c, r in zip(claim.quantities, reference.quantities))
    if disjoint:
        return "contradicted", "incompatible_quantity", "The aligned statements give non-overlapping quantities."
    return "uncertain", "overlapping_bounds", "The numerical bounds overlap; whether one entails the other depends on the meaning of the rule."


def tokens(text: str) -> set[str]:
    stop = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "can", "may", "customer",
            "within", "not", "must", "be", "in", "for", "after", "before", "if", "unless"}
    # Light stemming is retrieval-only. It must never participate in proof.
    words = {t for t in re.findall(r"[a-z]+", canonicalize(text)) if t not in stop}
    return {word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words}


def _check_simple(reference: str, answer: str) -> list[dict]:
    """Check sentence-like claims. 'uncertain' explicitly means engine abstention."""
    originals, claims = split_claims(reference), split_claims(answer)
    if not originals or not claims:
        raise ValueError("Reference and answer must both contain text.")
    units = []
    for number, original in enumerate(originals, 1):
        parts = conjunction_parts(canonicalize(original)) if not original.endswith("?") else [original]
        units.extend((part, original, number) for part in (parts if len(parts) > 1 else [original]))
    sentences = [part for part, _, _ in units]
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
                if _frame(claim) and all(_frame(analyzed[i]) and not sentences[i].endswith("?") for i in indices):
                    verdict, code, reason = "not_supported", "unmentioned_action", "The related statements describe other recognized actions, not this asserted action."
            else:
                verdict, code, reason = "not_supported", "no_evidence", "No lexical evidence was found in the reference; this is not a claim of real-world falsity."
                indices = []
        evidence = [{"text": original, "statement": number} for original, number in
                    dict.fromkeys((units[i][1], units[i][2]) for i in indices)] or None
        results.append({"claim": claim_text, "verdict": verdict, "reason_code": code,
                        "reason": reason, "evidence": evidence})
    return results


def check_answer(reference: str, answer: str) -> list[dict]:
    """Return parent claims, with component verdicts for simple conjunctions."""
    claims = split_claims(answer)
    if not split_claims(reference) or not claims:
        raise ValueError("Reference and answer must both contain text.")
    results = []
    for claim in claims:
        parts = conjunction_parts(canonicalize(claim)) if not claim.endswith("?") else [claim]
        if len(parts) == 1:
            results.extend(_check_simple(reference, claim))
            continue
        components = _check_simple(reference, "\n".join(parts))
        verdict = next((status for status in ("contradicted", "not_supported", "uncertain")
                        if any(c["verdict"] == status for c in components)), "supported")
        evidence = [{"text": text, "statement": number} for text, number in dict.fromkeys(
            (e["text"], e["statement"]) for component in components for e in component["evidence"] or [])] or None
        results.append({"claim": claim, "verdict": verdict, "reason_code": "compound_claim",
                        "reason": "Each component must be supported; see the individual component verdicts.",
                        "evidence": evidence, "components": components})
    return results
