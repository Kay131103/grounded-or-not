# Evaluation notes

Run `python -m grounded.evaluate` from the repository directory. The optional
`--cases path/to/cases.json` flag accepts another case set with the same schema.

Each case has an ID, domain, reference, one answer claim, and an expected verdict.
The four domains deliberately differ from the store-returns example used in the
three basic fixtures. Nevertheless, these cases were authored and inspected during
development; they are not a held-out test of real-world generalization.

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
- Support precision: correct support predictions / all support predictions.
- Support recall: correct support predictions / all expected supported cases.
- Abstention rate: uncertain predictions / all cases (including expected uncertainty).
- Confusion matrix: rows are expected labels; columns are predictions.

The checked-in `report.json` records the current output. Its 6/6 support precision
has a very small denominator and must not be treated as a general accuracy claim.
The ten mismatches are part of the result: three missed paraphrases and seven
unsupported cases on which the engine abstains.

For a stronger follow-up, have someone independently write a larger blind set,
freeze the implementation, run it once, and report the same metrics and errors.
