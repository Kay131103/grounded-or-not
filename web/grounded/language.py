"""Small syntactic frames with explicit roles; never a bag-of-words proof.

The verb lexicon provides inflections, not loose semantic synonyms. Unrecognized
constructions remain unparsed so callers can abstain.
"""

from dataclasses import dataclass
import re


# lemma: (third person present, past participle)
VERBS = {
    "approve": ("approves", "approved"), "verify": ("verifies", "verified"),
    "review": ("reviews", "reviewed"), "delete": ("deletes", "deleted"),
    "export": ("exports", "exported"), "reset": ("resets", "reset"),
    "cancel": ("cancels", "cancelled"), "renew": ("renews", "renewed"),
    "run": ("runs", "run"), "dispatch": ("dispatches", "dispatched"),
    "deliver": ("delivers", "delivered"), "encrypt": ("encrypts", "encrypted"),
    "store": ("stores", "stored"), "retain": ("retains", "retained"),
    "process": ("processes", "processed"), "archive": ("archives", "archived"),
    "receive": ("receives", "received"), "include": ("includes", "included"),
    "last": ("lasts", "lasted"), "expire": ("expires", "expired"),
    "pay": ("pays", "paid"), "return": ("returns", "returned"),
    "upload": ("uploads", "uploaded"), "download": ("downloads", "downloaded"),
    "inspect": ("inspects", "inspected"), "present": ("presents", "presented"),
}
PRESENT = {form: lemma for lemma, (third, _) in VERBS.items() for form in (lemma, third)}
PARTICIPLES = {past: lemma for lemma, (_, past) in VERBS.items()}
VERB_PATTERN = "|".join(sorted(PRESENT, key=len, reverse=True))
PAST_PATTERN = "|".join(sorted(PARTICIPLES, key=len, reverse=True))
ACTIVE = re.compile(
    rf"(?P<actor>.+?) (?:(?P<modal>can|must|should|may) )?"
    rf"(?P<negative>not |do not |does not )?(?P<verb>{VERB_PATTERN})"
    r"(?: (?P<object>.+))?"
)
PASSIVE = re.compile(
    rf"(?P<object>.+?) (?:(?P<modal>can|must|should|may) (?P<neg1>not )?be |"
    rf"(?:is|are) (?P<neg2>not )?)(?P<verb>{PAST_PATTERN})"
    r"(?: by (?P<actor>.+))?"
)
SCOPE = re.compile(r"\b(?:and|or|if|when|unless|after|before|only|never|all|some|either|neither|together|then)\b")


def noun(text: str) -> tuple[str, bool]:
    """Policy-generic singular/plural nouns; retain adjectives and ownership."""
    personal = text.startswith("your ")
    text = re.sub(r"^(?:a|an|the|your) ", "", text)
    words = text.split()
    if words:
        word = words[-1]
        if word.endswith("ies") and len(word) > 4:
            words[-1] = word[:-3] + "y"
        elif word.endswith("s") and len(word) > 3 and not word.endswith(("ss", "us", "is")):
            words[-1] = word[:-1]
    return " ".join(words), personal


@dataclass(frozen=True)
class Frame:
    actor: str
    predicate: str
    patient: str
    modal: str
    negated: bool
    personal_actor: bool = False
    personal_patient: bool = False
    adjunct: str = ""

    def roles(self) -> tuple[str, str, str, str]:
        return self.actor, self.predicate, self.patient, self.adjunct


def parse_frame(text: str) -> Frame | None:
    """Full-match only. Every role, modality, and modifier is retained."""
    if SCOPE.search(text):
        return None
    # A trailing duration modifies the action, not the nearest noun. Keep it
    # intact while aligning active and passive voice.
    duration = re.search(r" for <quantity\d+>$", text)
    adjunct = duration[0].strip() if duration else ""
    if duration:
        text = text[:duration.start()]
    nominal = re.fullmatch(
        r"(.+?) (?:needs?|requires?) (.+?)'s (approval|verification|review)", text
    )
    if nominal:
        patient, personal_patient = noun(nominal[1])
        actor, personal_actor = noun(nominal[2])
        predicate = {"approval": "approve", "verification": "verify", "review": "review"}[nominal[3]]
        return Frame(actor, predicate, patient, "must", False, personal_actor, personal_patient, adjunct)
    passive = PASSIVE.fullmatch(text)
    if passive:
        actor, personal_actor = noun(passive["actor"] or "")
        patient, personal_patient = noun(passive["object"])
        return Frame(actor, PARTICIPLES[passive["verb"]], patient, passive["modal"] or "fact",
                     bool(passive["neg1"] or passive["neg2"]), personal_actor, personal_patient, adjunct)
    active = ACTIVE.fullmatch(text)
    if active:
        actor, personal_actor = noun(active["actor"])
        patient, personal_patient = noun(active["object"] or "")
        # Do not swallow an unrecognized auxiliary, adverb, or past-tense prefix
        # into the subject and then claim a role mismatch.
        if re.search(r"\b(?:not|do|does|did|was|were|will|has|have|can|must|may|should)\b|\bly\b|\w+ly\b", actor):
            return None
        return Frame(actor, PRESENT[active["verb"]], patient, active["modal"] or "fact",
                     bool(active["negative"]), personal_actor, personal_patient, adjunct)
    return None


def frame_relation(claim: Frame, reference: Frame) -> tuple[str, str, str] | None:
    if claim.roles() == reference.roles():
        if ((reference.personal_actor and not claim.personal_actor) or
                (reference.personal_patient and not claim.personal_patient)):
            return "not_supported", "broadened_scope", "A statement about your specific item does not establish a general policy."
        if claim.modal != reference.modal:
            return "not_supported", "changed_modality", "Permission, obligation, and statements of fact are not interchangeable."
        if claim.negated != reference.negated:
            return "contradicted", "opposite_polarity", "The same action and roles are explicitly affirmed and negated."
        return "supported", "matching_roles", "The action, actor, object, modality, and scope align despite grammatical differences."
    if claim.predicate == reference.predicate:
        # An omitted passive agent is less specific, but do not infer it here.
        if not claim.actor or not reference.actor:
            return None
        return "not_supported", "changed_roles", "The same action is described with a different actor or object."
    return None


def conjunction_parts(text: str) -> list[str]:
    """Expand a simple positive conjunction, retaining its shared subject/modal.

    Called on canonical text. Do not split conditional/negative/alternative
    constructions, where conjunction scope can change the meaning.
    """
    if " and " not in text or re.search(
        r"\b(?:not|if|when|unless|after|before|only|never|all|some|either|neither|or|together|then)\b", text
    ):
        return [text]
    parts = text.split(" and ")
    first = parts[0]
    active = ACTIVE.fullmatch(first)
    passive = PASSIVE.fullmatch(first)
    if active and parse_frame(first):
        head = active["actor"] + (" " + active["modal"] if active["modal"] else "")
    elif passive and parse_frame(first):
        head = passive["object"]
    else:
        return [text]
    expanded = [first]
    for part in parts[1:]:
        if parse_frame(part):
            expanded.append(part)
        elif parse_frame(f"{head} {part}"):
            expanded.append(f"{head} {part}")
        else:
            return [text]
    return expanded
