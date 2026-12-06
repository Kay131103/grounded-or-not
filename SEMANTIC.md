# Experimental local semantic backend

The rules are reliable only within a narrow grammar. To explore unfamiliar
paraphrases, this project also provides a local natural-language inference (NLI)
fallback. **It is experimental, not evidence that the checker handles most documents.**

## Setup and use

```sh
python -m pip install -r requirements-semantic.txt
python -m grounded.download_model
python -m grounded --backend hybrid --reference examples/hotel-policy.txt --answer examples/hotel-answer.txt
```

The default CLI still uses `--backend rules` and needs no dependencies or model.
The optional setup downloads about 576 MB into the ignored `.models` directory.
It needs network access once; inference loads local files only, does not send
document text to a service, and does not require a paid API or API key. CPU startup
and inference are noticeably slower than the rules. Weights are not committed.

The model is [cross-encoder/nli-deberta-v3-small](https://huggingface.co/cross-encoder/nli-deberta-v3-small),
pinned to revision `fa2804872c3b4bd748f38c0185cc85775361e735`. The model card lists
Apache-2.0 licensing and training on SNLI/MultiNLI. We load only safetensors,
disable remote code, and read class labels from the model config. Tested locally
with CPU PyTorch 2.6.0 and Transformers 5.24.1.

## How the fallback works

1. Run the existing rules. Keep recognized matches, contradictions, role/condition
   errors, questions, and conflicting references.
2. Reconsider only unresolved wording, unmentioned actions, and missing lexical
   evidence. Simple compound claims are processed component by component.
3. Score the full reference when it fits in 512 tokens with the claim. Also score
   up to eight related sentence anchors, excluding headings. Each can also yield
   a two-sentence passage retaining preceding context (up to 16 passages total).
   A passage starting with a pronoun includes its preceding statement. Duplicate
   windows are removed.
4. Longer documents are split into at most 16 contiguous windows. Oversized
   individual statements or more than 16 windows cause abstention. No input is
   silently truncated. Cross-window exceptions and distant pronouns remain a limitation.
5. An entailment score of at least 0.95 can support a claim, subject to guards for
   changed numbers, conditions, complex negation, and simple past/future tense.
6. A contradiction score of at least 0.95 can contradict a claim. A short passage
   also needs a whole-document contradiction score of at least 0.90. Missing lexical
   evidence cannot be turned into a contradiction. When a claim has a recognized
   action but the reference never mentions that action family, a model-only
   contradiction is downgraded to unsupported. This lexical guard can miss
   paraphrased contradictions. Conflicting positive and negative evidence yields uncertainty.
7. Consistently neutral scores of at least 0.90 yield unsupported. Other cases
   abstain or preserve the rules' absence-of-evidence verdict.

The JSON includes the model revision, scored windows, original evidence quotes,
and raw softmax scores. **These scores are not calibrated probabilities that a
verdict is correct.** The thresholds are engineering choices evaluated on small
development sets, not a statistical guarantee.

## Reproduce the comparison

```sh
python -m grounded.evaluate --documents evaluation/documents.json
python -m grounded.evaluate --documents evaluation/documents.json --backend hybrid
python -m grounded.evaluate --documents evaluation/validation-documents.json
python -m grounded.evaluate --documents evaluation/validation-documents.json --backend hybrid
```

| Set | Rules | Hybrid |
| --- | --- | --- |
| Original development cases | 31/32 | 31/32 |
| Challenge development cases | 20/24 | 22/24 |
| Equipment regressions | 12/12 | 12/12 |
| Ten broader policy documents, current | 10/40 | 28/40 |
| Five later documents, current tuning result | 4/20 | 13/20 |

The ten-document set covers hospitality, education, IT, museum admission, freight,
expenses, hosting, workshops, retention, and transit. It was used to improve the
fallback and is a development set. The later set covers repair service, venue
booking, libraries, contests, and shared workspaces. It initially scored 9/20 with
the implementation frozen. Its failures subsequently guided count/rate rules,
context retrieval, and a contradiction guard; it is now a tuning set. Neither its
reference texts nor its expected labels were changed. Decision thresholds remain
0.95/0.90. Both sets are agent-authored, not independent external benchmarks.

Hybrid made zero false-support predictions on the current runs. On the later
set it still recognizes only 5 of 10 supported claims, but makes zero false
contradictions, abstains on five cases, and matches 13 of 20 four-way labels.
The ten-document set still has two false-contradiction predictions. These small,
tuned results do not establish broad reliability on unseen user documents.

Saved results:

- `evaluation/documents-baseline.json`: rules on the ten-document set.
- `evaluation/hybrid/*-report.json`: model-backed evaluations before the latest tuning.
- `evaluation/validation-rules.json`, `evaluation/validation-hybrid.json`: the original
  five-document run, preserved at 1/20 and 9/20.
- `evaluation/tuning/`: current reports, including the 13/20 hybrid result and
  reruns of all earlier suites.
- `evaluation/semantic-first-pass.json`: the initial experiment, including its
  three false-support predictions on challenge cases before guards were added.

## What the experiment taught us

The initial model treated some conditional statements as unconditional, confused
past and present tense, and classified unrelated passages as contradictions.
Guards reduced those failures on the development cases, but reduced coverage too.
The original fresh validation was weak; its later tuned score is not independent
validation. Keep the default rules-only solution for the
small take-home scope, and present the semantic backend as an experiment with
measured limitations. A claim of broad reliability would require independent,
representative evaluation and further model/pipeline work.
