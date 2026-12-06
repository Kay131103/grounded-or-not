# Grounded or not

A rule-based checker for grounding AI answers in a reference document, with an
optional experimental local-model fallback.
It returns a verdict, quoted evidence, and a reason for each sentence-like claim.
The rules work across subjects; there are no special branches for refunds,
returns, shipping, or other policy topics. This is a conservative prototype,
not a general natural-language inference model.

## Run it

The default backend requires **Python 3.10+**. No installation, API keys, network
access, or model downloads are needed for this backend.
From the repository directory:

```sh
python -m grounded --reference examples/policy.txt --answer examples/mixed.txt
```

Run the tests and the separate evaluation:

```sh
python -m unittest discover -s tests -v
python -m grounded.evaluate
python -m grounded.evaluate --cases evaluation/challenge.json
python -m grounded.evaluate --cases examples/equipment-loans/expected.json --reference examples/equipment-loans/policy.txt
python -m grounded.evaluate --documents evaluation/documents.json
```

## Does it work on most documents?

**That has not been demonstrated.** Current results on ten broader policy documents
are 10/40 for rules and 28/40 for the optional hybrid backend. The five-document
set improved from an initial hybrid score of 9/20 to **13/20 (65%)** after targeted
improvements (current rules: 4/20).
Many remaining cases abstain, and some are misclassified. Zero observed false
support on these small sets is not a guarantee. All documents are fictional and
agent-authored, not an independent production benchmark.

The first five-document run used a frozen implementation. Its failures have since
guided changes, so this is now a **development/tuning set, not held-out validation**.
Its document text and labels are unchanged; the initial 9/20 report is preserved.
Keep the model backend experimental. See [setup, results, and limitations](SEMANTIC.md).
This project is a transparent take-home prototype, not a validated general-purpose
document checker. Inputs are extracted English text, not PDF/DOCX files or tables.

## What the verdicts mean

| Verdict | Meaning |
| --- | --- |
| `supported` | All recognized roles, modality, conditions, and quantities align; simple compounds require support for every component. |
| `contradicted` | Aligned statements have opposite polarity or incompatible numerical quantities. |
| `not_supported` | Evidence is absent, or a recognized claim changes roles, modality, requirements, or conditions. |
| `uncertain` | Related text exists, but the checker cannot establish the relationship; also used for conflicting references. |

**Unsupported does not mean false. Uncertain means the engine is abstaining.**
Even the absence-of-evidence verdict is heuristic: a paraphrase with no shared
vocabulary can be missed. The checker assesses what the reference says, not
whether the reference is true in the real world.

## Example output

Reference: `Passwords expire every 90 days.`

Answer: `Passwords expire every 30 days.`

```json
{
  "claim": "Passwords expire every 30 days.",
  "verdict": "contradicted",
  "reason_code": "incompatible_quantity",
  "reason": "The aligned statements give non-overlapping quantities.",
  "evidence": [
    {"text": "Passwords expire every 90 days.", "statement": 1}
  ]
}
```

The CLI wraps results in `claims` and includes counts in `summary`. Evidence
contains original text and 1-based statement numbers. On an uncertain result,
evidence is a candidate for inspection, **not proof**. No candidate yields `null`.
Simple compound claims also include `components`, each with its own verdict and
evidence. The parent is supported only if every component is supported. A
contradicted component makes the parent contradicted; otherwise an unsupported
component takes priority over uncertainty. Evidence always quotes the original
reference, including when a component was extracted from a longer sentence.

## Core logic

```text
Reference + answer
        |
Split into statements
        |
Normalize limited phrases; extract actor/action/object
        |
Extract trailing conditions, negation, and quantities
        |
Compare aligned statements across the entire reference
        |
Proven match / contradiction / missing condition?
        | no
Retrieve related evidence by word overlap, then abstain
```

1. **Statement splitting.** Split newlines, bullets, sentence endings, and
   semicolons. Expand simple positive conjunctions, retaining a shared subject
   and modality. Leave conditional, negative, alternative, and other complex
   conjunctions intact. Decimal points inside numbers are preserved.
2. **Canonicalization.** Expand contractions and a small set of equivalent phrases:
   `are allowed to` → `can`, `are required to` → `must`, `mandatory` → `required`.
   In this customer-support setting, `you` refers to `customers`, and sentence-initial
   `Customers may` is treated as permission. Other roles remain distinct.
   Recurring adverbs such as `monthly` align with `each month`. These rewrites
   do not apply to adjectives such as `a monthly report`.
   Bounded identification phrases align `show photo ID` with `present photo
   identification`. In that context, `when collecting equipment/items/devices`
   aligns with `at collection`; this is an explicit pickup-policy assumption,
   not a general-purpose paraphrase rule. Missing `photo` is not erased.
3. **Generic fact alignment.** Replace recognized quantities with ordered placeholders.
   A small verb-inflection lexicon recognizes actor, action, object, modality, and
   negation in active/passive statements. `A manager must approve expenses` aligns
   with `Expenses must be approved by a manager` and `Expenses require a manager's
   approval`. Changed actors or objects are unsupported. General policy nouns can
   support a corresponding `your` instance; the reverse generalization is rejected.
   Unrecognized syntax falls back to literal alignment or abstention.
4. **Quantities.** Compare exact values and ranges using `Decimal`. Convert fixed
   minutes/hours/days/weeks/months/years: `48 hours` equals `2 days`, and `12 months`
   equals `1 year` (a fixed 365/12-day month; near-boundary pairs such as `1 month`
   versus `30 days` abstain instead of contradicting). Keep business days and
   storage units separate: their calendar mapping is not exact.
   `3–5 minutes` conflicts with `8–10 minutes`. Two upper-bounded windows
   (`within`/`at most`) follow entailment direction: a stricter reference window
   supports a weaker answer window (`within 30 days` entails `within 90 days`),
   while a stricter answer window is unsupported rather than presumed false.
   Overlapping bounds and differing quantities in permissions/obligations yield
   uncertainty rather than a guessed contradiction.
   Countable items such as people, photographs, questions, and attachments are
   recognized too. In policy prose, `Each <recipient> may ... N <items>` is treated
   as an allowance cap; larger counts contradict it. This is an explicit policy
   assumption, not a general rule about permissions. Ordinary `can` statements,
   durations, and smaller counts still abstain. Changing a charging basis from
   `per hour` to `per visit` is unsupported even if the amount is unchanged.
   Currency amounts support dollars, euros, pounds, rupees, and USD/EUR/GBP/INR
   codes. Symbols normalize to currency words, but unspecified dollars (`$`) are
   not assumed to be USD. No exchange rates or period conversions are inferred.
5. **Conditions and negation.** Preserve trailing `if`, `unless`, `after`, `before`,
   `only if`, `only when`, and `provided that` clauses. Missing conditions are
   unsupported. Changed conditions are also unsupported, rather than presumed false.
   Simple explicit negation can
   contradict an otherwise identical statement; complex logical scope abstains.
6. **Reference conflicts.** If one statement supports a claim and another explicitly
   contradicts it under the same conditions, return `uncertain` with both quotes.
7. **Fallback retrieval.** Light stemming and word overlap retrieve up to two
   candidate statements. They never establish support or contradiction. If the
   retrieved statements and claim all parse but describe different actions, the
   claim is unsupported; otherwise unfamiliar wording remains uncertain.

## Examples and tests

The three original cases use a fictional [store policy](examples/policy.txt):

| Answer | Expected verdicts |
| --- | --- |
| [supported.txt](examples/supported.txt) | Three supported claims, including permission/contraction normalization. |
| [unsupported.txt](examples/unsupported.txt) | Two services absent from the reference. |
| [mixed.txt](examples/mixed.txt) | One supported, one contradicted, one unsupported, one uncertain claim. |

The tests cover the examples, role and word-order changes, added clauses,
conditions, permissions versus obligations, exact quantities, unit conversions,
overlapping ranges, reference conflicts, questions, decimals, and CLI errors.
The same numerical tests run against different subjects and values to check that
the engine does not depend on a particular policy topic. Active/passive tests also
vary actors and verbs, then swap roles or add negation to probe false matches.

## Evaluation: successes and failures

[32 original cases](evaluation/cases.json) cover shipping, subscriptions,
account access, and storage. [24 additional challenge cases](evaluation/challenge.json)
cover active/passive voice, compound claims, roles, scope, and misleading modifiers.
The challenge labels were written before the latest language-rule changes, but
both sets were inspected during development: **neither is an independent or blind
benchmark**. Original evaluation labels were not changed to improve scores.
See [evaluation notes](evaluation/README.md).

Current results, reproducible with the two evaluation commands above:

| Metric | Original cases | Challenge cases |
| --- | --- | --- |
| Correct four-way labels before this revision | 22 / 32 | 1 / 24 |
| Correct four-way labels now | 31 / 32 (96.875%) | 20 / 24 (83.33%) |
| False `supported` verdicts | 0 | 0 |
| Support precision | 8 / 8 | 7 / 7 |
| Support recall | 8 / 9 | 7 / 8 |
| Engine abstentions (`uncertain`) | 4 / 32 | 5 / 24 |

Zero false support on just 15 support predictions is **not** evidence of general
reliability. Five misses remain: two paraphrases and three unsupported cases that
receive uncertainty. The evaluation prints the full confusion matrix and every
mismatch. [Baseline results](evaluation/baseline.json) preserve the prior engine's
outputs so progress is visible rather than inferred from passing unit tests.

A subsequent [equipment-loan policy](examples/equipment-loans/policy.txt) scored
9/12 before targeted improvements and 12/12 after adding bounded identification
phrases, inspection inflections, and currency quantities. Its unchanged labels,
baseline, and detailed results are saved in that directory. It is now a regression
set used for tuning, **not independent validation**. The older evaluations remain
31/32 and 20/24. Regression tests include nearby negative counterexamples.

## Limitations and next improvement

- Novel paraphrases still abstain: `Orders leave our warehouse` versus `We dispatch
  orders`, or `approve` versus `authorize`, are not treated as automatic synonyms.
- The actor/action/object grammar has a bounded verb lexicon and simplified noun
  inflection. It does not understand arbitrary syntax, proper-name inflection, or
  cross-sentence pronouns. Its general-to-personal inference assumes policy prose.
- Sentence-like claims are not fully atomic. Complex conjunctions can still receive
  a single uncertainty verdict. Abbreviations and complex punctuation
  can confuse splitting; there is no pronoun or table interpretation.
- Quantities are treated as exact unless a recognized bound/range says otherwise.
  Natural-language approximations, calendars, exchange rates, and thousands separators
  are not interpreted. Fixed-day conversion assumes a duration of 24 hours, and
  months use a fixed 365/12-day convention; real calendar months vary.
- Negation support is limited. Complex scope, verb inflection, and implicit
  contradictions can be missed. Differing categorical values are not automatically
  considered mutually exclusive.
- Matching a sentence does not guarantee consistency with every unparsed exception
  elsewhere in the document. Separate statements may support separate components,
  but there is no general multi-step inference across sentences.
- A changed time origin is unsupported, not automatically contradictory: both events
  might occur at the same time. Different permissions can also coexist.
- Required-fact omissions are not scored without a customer question or explicit
  checklist. Only conditions omitted from aligned claims are flagged.

**What I would change next:** evaluate on an independently written set before
expanding the grammar further. Broader paraphrases are the next capability gap;
if adding a local entailment model, keep this evidence contract
and evaluate its false-support rate rather than trusting its confidence scores.

## Python interface and exit codes

```python
from grounded import check_answer

results = check_answer(
    reference="Sessions last 48 hours.",
    answer="Sessions last two days.",
)
assert results[0]["verdict"] == "supported"
```

Input files must be UTF-8 (BOM accepted). Both inputs must contain text.
The CLI exits 0 after a successful check. With `--fail-on-unsupported`, any verdict
other than `supported` exits 1, including `uncertain`. Invalid inputs/file errors
exit 2. Evaluation exits 0 when its report is generated, even when it reports misses.

## Files

- `grounded/checker.py`: normalization, fact alignment, comparison, evidence.
- `grounded/language.py`: grammatical roles, inflections, and simple conjunctions.
- `grounded/__main__.py`: file input, JSON output, CLI status codes.
- `grounded/evaluate.py`: evaluation metrics and mismatch reporting.
- `grounded/semantic.py`: experimental local-model fallback and decision guards.
- `grounded/download_model.py`: explicit download of the pinned optional model.
- `tests/test_checker.py`: regression and CLI tests.
- `evaluation/`: labeled cases and evaluation documentation.

Built with Codex. All examples are fictional. The default backend uses only the
Python standard library; the experimental backend has separate optional dependencies.
