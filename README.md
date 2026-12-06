# Grounded or not

A small, conservative checker for AI support answers. It splits an answer into
statements, checks each against a reference, and returns a verdict, an explanation,
and quoted evidence. No API keys, network requests, dependencies, or model downloads.

**Python 3.10+**. From this directory, run:

```sh
python -m grounded --reference examples/policy.txt --answer examples/mixed.txt
```

Run the tests:

```sh
python -m unittest discover -s tests -v
```

## Example

Reference: “Clearance items cannot be returned.”

Answer: “Clearance items can be returned.”

```json
{
  "claim": "Clearance items can be returned.",
  "verdict": "contradicted",
  "reason_code": "conflicting_value",
  "reason": "The claim gives a value or requirement incompatible with the reference.",
  "evidence": [
    {"text": "Clearance items cannot be returned.", "statement": 5}
  ]
}
```

The CLI wraps the results in `claims` and includes verdict counts in `summary`.
Evidence statement numbers are 1-based positions in the split reference.
`evidence: null` means no sufficiently related statement was found.
An evidence quote on an unsupported result is a candidate, **not proof**.

## Verdicts

| Verdict | Meaning |
| --- | --- |
| `supported` | Exact reference text or a recognized fact with matching conditions. |
| `contradicted` | A recognized policy rule conflicts with the answer. |
| `not_supported` | Insufficient evidence, missing conditions, ambiguous reference, or unrecognized wording. This does not mean false. |

The `reason_code` distinguishes these abstention reasons. There is no invented
confidence score. A changed refund time is conservatively unsupported rather
than automatically contradicted: a promise to refund within seven days does not
necessarily exclude a refund earlier than that.

## Three original cases

All use the fictional [store policy](examples/policy.txt).

| Answer file | Expected results |
| --- | --- |
| [supported.txt](examples/supported.txt) | Three supported statements, including a recognized paraphrase. |
| [unsupported.txt](examples/unsupported.txt) | Two unmentioned services, neither supported. |
| [mixed.txt](examples/mixed.txt) | One supported, one contradicted, two unsupported statements. |

## How it works

1. Split lines, sentences, and semicolons; remove bullet markers.
2. Parse a deliberately bounded grammar of return windows, item condition,
   receipt requirements, refund method/time, shipping costs, and clearance rules.
3. Compare facts on the same topic, retaining conditions and exceptions.
   A combined refund statement can support a claim about its payment method alone.
4. Outside that grammar, allow normalized exact text matches. Otherwise retrieve
   candidate evidence by word overlap and abstain. **Overlap never proves support.**

Patterns must match the whole statement, so an added phrase such as “and include
a bonus” cannot be silently ignored. Differing recognized statements on the same
topic cause abstention, even if one exactly matches the answer.

The checker treats recognized policy rules as normative: an unused-item rule
excludes used items, and a stated return window is a maximum. Those are explicit
domain assumptions, not general natural-language inference rules.

## Python interface and exit codes

```python
from grounded import check_answer

results = check_answer(reference="Clearance items cannot be returned.",
                       answer="Clearance items are not returnable.")
assert results[0]["verdict"] == "supported"
```

Inputs must contain text. CLI files are UTF-8 (BOM accepted).
Normal successful execution exits 0 regardless of verdict. Add
`--fail-on-unsupported` to exit 1 when any claim is unsupported or contradicted.
Invalid arguments, empty inputs, and file errors exit 2 with a readable error.

## What it gets wrong

- This is a support-policy prototype, not general semantic verification. Novel
  paraphrases and facts in other domains often receive an abstention.
- Claims are sentence-like units. Conjunctions remain together, so a sentence
  with several independent assertions may get one verdict. Abbreviations and
  complex punctuation can confuse splitting.
- It does not combine rules across topics, resolve pronouns, infer customer-specific
  eligibility, or apply a clearance exception to a general return statement.
- Exact matches establish that a document says something, not that it is true in
  the world. Unparsed contradictions elsewhere in the document can be missed.
- Word overlap can retrieve an irrelevant quote or miss a relevant paraphrase.
- Timing comparisons are intentionally incomplete. A narrower 20-day return
  statement is not labeled a contradiction of a 30-day policy, but is left unresolved.
- Required-fact omissions are not scored: without a customer question or explicit
  checklist, not every policy detail belongs in every answer. Missing conditions
  within a recognized claim are flagged instead.

## What I would change next

Improve clause extraction and scope handling first: split independent assertions
while preserving negation, exceptions, and time origins. I would build a larger
hand-labeled set of paraphrases and minimal counterexamples, then measure false
support and abstention rates before expanding the grammar or adding a model.

## Development and verification

Built with Codex. The implementation prioritizes explainable evidence and avoiding
false support over broad linguistic coverage. Tests exercise the three examples,
changed numbers, negation, missing conditions, extra unsupported clauses,
contradictory references, unknown domains, and actual CLI execution/errors.

All example content is fictional. The project uses only the Python standard library.

## Publish the submission

After authenticating GitHub CLI and configuring your Git author identity, run:

```sh
gh auth login -h github.com
git init -b main
git add README.md .gitignore grounded examples tests
git commit -m "Build conservative policy grounding checker"
gh repo create grounded-or-not --public --source=. --remote=origin --push
```

Choose another repository name if `grounded-or-not` already exists in your account.
