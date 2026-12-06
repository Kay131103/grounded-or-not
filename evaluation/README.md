# Evaluation notes

Run `python -m grounded.evaluate` from the repository directory. The optional
`--cases path/to/cases.json` flag accepts another case set with the same schema.

Each case has an ID, domain, reference, one answer claim, and an expected verdict.
The four domains deliberately differ from the store-returns example used in the
three basic fixtures. Nevertheless, these cases were authored and inspected during
development; they are not a held-out test of real-world generalization.

`challenge.json` adds 24 cases. They were authored before the latest language
implementation, then inspected while developing it. This is another development
set, not a blind benchmark. Run it with:

```sh
python -m grounded.evaluate --cases evaluation/challenge.json
```

Labels use these conventions:

- Supported: the document establishes the whole claim, including a reasonable
  paraphrase, even if the checker cannot recognize it.
- Contradicted: explicit opposing statements or incompatible exact facts.
- Not supported: additional claims, altered roles/conditions, or unmentioned facts
  which the document does not establish. This need not mean the claim is false.
- Uncertain: deliberately ambiguous bounds, permissions, or contradictory references
  for which this exercise does not force a binary interpretation.

Expected labels stay fixed when the engine abstains. For example, the supported
shipping paraphrase remains labeled supported even though the checker returns
uncertain. These misses appear in the report rather than being converted into
passing expectations. Unit tests check report integrity without an accuracy threshold.

Metrics:

- Accuracy: exact four-way label matches / all cases.
- False supports: predictions of supported whose expected label is something else.
- False contradictions: predictions of contradicted whose expected label is something else.
- Support precision: correct support predictions / all support predictions.
- Support recall: correct support predictions / all expected supported cases.
- Abstention rate: uncertain predictions / all cases (including expected uncertainty).
- Confusion matrix: rows are expected labels; columns are predictions.

The checked-in `report.json` and `challenge-report.json` record the current output.
The original set scores 31/32; the challenge set scores 20/24. Support precision
is 8/8 and 7/7 respectively, with very small denominators; these are not general
accuracy claims. Two paraphrases and three unsupported cases still cause abstention.

`baseline.json` records both sets against the prior engine (commit `610ac1c`),
before the latest grammar changes: 22/32 on the original set and 1/24 on the
challenge set. The prior engine abstained on every challenge case. No original
evaluation labels were changed in this revision. Regression expectations were
updated where recognized changes now receive unsupported rather than uncertain.

For a stronger follow-up, have someone independently write a larger blind set,
freeze the implementation, run it once, and report the same metrics and errors.

## Broader document experiment

`documents.json` adds ten multi-paragraph policy documents and 40 labeled claims.
`validation-documents.json` adds five later documents and 20 claims. Use
`--documents` instead of `--cases` with the evaluator; add `--backend hybrid` for
the optional downloaded local model. Reports include per-domain counts.

The initial later-set run used frozen inference behavior and scored 9/20 with the
hybrid backend. That report is preserved. Subsequent improvements used these cases,
so they are now a tuning set, not held-out validation. The labels and document text
remain unchanged; the current hybrid result is 13/20 in `tuning/validation-hybrid.json`.
It is still agent-authored, not independently authored. See
[the semantic experiment](../SEMANTIC.md) for the results and why
the optional model is explicitly experimental. The earlier per-case development
scores should not be substituted for these broader-document results.
