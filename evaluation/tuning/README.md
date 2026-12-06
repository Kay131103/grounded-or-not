# Current tuning results

These reports use the same cases and labels as the earlier evaluations. In
particular, `evaluation/validation-documents.json` has not changed (Git blob
`7851f911789712cea522f60d08d952db3a977de5`). Its initial frozen score was 9/20;
the current hybrid score is 13/20. It has now been used for development, so it
must no longer be described as held-out validation.

The improvement comes from countable quantities, per-recipient item allowances,
charging-basis comparisons, contextual passages, and a guard against model-only
contradictions for actions unmentioned in the reference. No model thresholds or
expected labels were changed. The allowance rule is an explicit policy-prose
assumption; ordinary capability statements and duration permissions still abstain.

Current hybrid results:

| Set | Correct | False support | False contradiction |
| --- | --- | --- | --- |
| Five-document tuning set | 13/20 | 0 | 0 |
| Original development cases | 31/32 | 0 | 0 |
| Challenge development cases | 22/24 | 0 | 0 |
| Equipment regressions | 12/12 | 0 | 0 |
| Ten broader documents | 28/40 | 0 | 2 |

Reproduce the target score with the optional model installed:

```sh
python -m grounded.evaluate --documents evaluation/validation-documents.json --backend hybrid
```

The reports retain all seven misses on the five-document set. Five are abstentions;
two supported claims are classified as unsupported. Further independent evaluation
is needed before making claims about general reliability.
