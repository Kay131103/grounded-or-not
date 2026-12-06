# Equipment-loan policy check

This fictional document was written after the previous grammar revision. Expected
labels were saved before its first run against the unchanged checker at `f7f15a0`.
That run matched 9/12 labels; `baseline-report.json` preserves its report.

It exposed three gaps: identification paraphrases, currency amounts, and the
verb `inspect` in passive voice. Those gaps were then used to improve the checker.
The unchanged 12 labels now all match. This is consequently a development and
regression fixture, not a blind test or evidence of general accuracy.

Run the answer through the CLI:

```sh
python -m grounded --reference examples/equipment-loans/policy.txt --answer examples/equipment-loans/answer.txt
```

Compare against the labels:

```sh
python -m grounded.evaluate --cases examples/equipment-loans/expected.json --reference examples/equipment-loans/policy.txt
```

`results.json` contains current claim verdicts and evidence; `report.json` contains
current metrics. The tests also check altered roles, omitted photo requirements,
changed collection times, currency mismatches, and changed charging periods.
