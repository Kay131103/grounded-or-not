# Grounded or not

A dependency-free checker for grounding AI answers in a reference document.
It returns a verdict, quoted evidence, and a reason for each sentence-like claim.
The rules work across subjects; there are no special branches for refunds,
returns, shipping, or other policy topics. This is a conservative prototype,
not a general natural-language inference model.

## Run it

Requires **Python 3.10+**. No installation, API keys, network access, or model downloads.
From the repository directory:

```sh
python -m grounded --reference examples/policy.txt --answer examples/mixed.txt
```

Run the tests and the separate evaluation:

```sh
python -m unittest discover -s tests -v
python -m grounded.evaluate
```

## What the verdicts mean

| Verdict | Meaning |
| --- | --- |
| `supported` | The entire statement matches after limited normalization, or aligned quantities are equivalent. |
| `contradicted` | Aligned statements have opposite polarity or incompatible numerical quantities. |
| `not_supported` | No lexical evidence was found, or a matching rule has a condition the answer omitted. |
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

## Core logic

```text
Reference + answer
        |
Split into statements
        |
Normalize limited equivalent phrases; preserve word order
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
   semicolons. Preserve conjunctions because splitting them carelessly can lose
   negation or conditions. Decimal points inside numbers are preserved.
2. **Canonicalization.** Expand contractions and a small set of equivalent phrases:
   `are allowed to` → `can`, `are required to` → `must`, `mandatory` → `required`.
   In this customer-support setting, `you` refers to `customers`, and sentence-initial
   `Customers may` is treated as permission. Other roles remain distinct.
3. **Generic fact alignment.** Replace recognized quantities with ordered placeholders.
   Everything else in the statement must still match. This preserves who does what
   to whom; reordered words and added clauses do not qualify as support.
4. **Quantities.** Compare exact values and ranges using `Decimal`. Convert fixed
   minutes/hours/days/weeks; keep business days, months, years, and storage units
   separate. `48 hours` equals `2 days`. `3–5 minutes` conflicts with `8–10 minutes`.
   Overlapping bounds and differing quantities in permissions/obligations yield
   uncertainty rather than a guessed contradiction.
5. **Conditions and negation.** Preserve trailing `if`, `unless`, `after`, `before`,
   `only if`, `only when`, and `provided that` clauses. Missing conditions are
   unsupported. Different conditions are uncertain. Simple explicit negation can
   contradict an otherwise identical statement; complex logical scope abstains.
6. **Reference conflicts.** If one statement supports a claim and another explicitly
   contradicts it under the same conditions, return `uncertain` with both quotes.
7. **Fallback retrieval.** Light stemming and word overlap retrieve up to two
   candidate statements. They never establish support or contradiction.

## Examples and tests

The three original cases use a fictional [store policy](examples/policy.txt):

| Answer | Expected verdicts |
| --- | --- |
| [supported.txt](examples/supported.txt) | Three supported claims, including permission/contraction normalization. |
| [unsupported.txt](examples/unsupported.txt) | Two services absent from the reference. |
| [mixed.txt](examples/mixed.txt) | One supported, one contradicted, two uncertain claims. |

The tests cover the examples, role and word-order changes, added clauses,
conditions, permissions versus obligations, exact quantities, unit conversions,
overlapping ranges, reference conflicts, questions, decimals, and CLI errors.
The same numerical tests run against different subjects and values to check that
the engine does not depend on a particular policy topic.

## Evaluation: successes and failures

[32 hand-labeled cases](evaluation/cases.json) cover shipping, subscriptions,
account access, and storage. These are authored development examples, **not an
independent or blind benchmark**. They were inspected during development. Labels
represent the expected relationship, not the desired output of the implementation;
misses are retained. See [evaluation notes](evaluation/README.md).

Current results, reproducible with `python -m grounded.evaluate`:

| Metric | Result |
| --- | --- |
| Correct four-way labels | 22 / 32 (68.75%) |
| False `supported` verdicts | 0 / 32 |
| Support precision | 6 / 6 |
| Support recall | 6 / 9 (66.67%) |
| Engine abstentions (`uncertain`) | 13 / 32 (40.625%) |

Zero false support on six support predictions is **not** evidence of general
reliability. All three missed supported claims are paraphrases. Seven cases labeled
unsupported receive uncertainty instead. The evaluation prints the full confusion
matrix and every mismatch; passing unit tests does not make those misses disappear.

## Limitations and next improvement

- Novel paraphrases frequently abstain. For example, `Subscriptions renew monthly`
  and `Your subscription renews each month` are not proven equivalent.
- Sentence-like claims are not fully atomic. Multiple assertions in one sentence
  can receive a single uncertainty verdict. Abbreviations and complex punctuation
  can confuse splitting; there is no pronoun or table interpretation.
- Quantities are treated as exact unless a recognized bound/range says otherwise.
  Natural-language approximations, calendars, currencies, and thousands separators
  are not interpreted. Fixed-day conversion assumes a duration of 24 hours.
- Negation support is limited. Complex scope, verb inflection, and implicit
  contradictions can be missed. Differing categorical values are not automatically
  considered mutually exclusive.
- Matching a sentence does not guarantee consistency with every unparsed exception
  elsewhere in the document. Rules are not combined across sentences.
- A changed time origin is uncertain, not automatically contradictory: both events
  might occur at the same time. Different permissions can also coexist.
- Required-fact omissions are not scored without a customer question or explicit
  checklist. Only conditions omitted from aligned claims are flagged.

**What I would change next:** improve clause extraction and role-preserving
paraphrase handling, then evaluate on an independently written set before claiming
better accuracy. If adding a local entailment model, keep this evidence contract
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
- `grounded/__main__.py`: file input, JSON output, CLI status codes.
- `grounded/evaluate.py`: evaluation metrics and mismatch reporting.
- `tests/test_checker.py`: regression and CLI tests.
- `evaluation/`: labeled cases and evaluation documentation.

Built with Codex. All examples are fictional; only the Python standard library is used.
