"""Report errors as well as successes on the committed, hand-labeled fixture."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .checker import STATUSES, check_answer


def evaluate(cases: list[dict], checker=check_answer) -> dict:
    confusion = {label: {predicted: 0 for predicted in STATUSES} for label in STATUSES}
    errors = []
    predictions = Counter()
    correct = 0
    domains = {}
    for case in cases:
        expected = case["expected"]
        if expected not in STATUSES:
            raise ValueError(f"Unknown label in {case['id']}: {expected}")
        results = checker(case["reference"], case["answer"])
        if len(results) != 1:
            raise ValueError(f"Evaluation case {case['id']} must have one claim.")
        result = results[0]
        predicted = result["verdict"]
        confusion[expected][predicted] += 1
        predictions[predicted] += 1
        correct += expected == predicted
        domain = domains.setdefault(case["domain"], {"cases": 0, "correct": 0, "false_supports": 0, "false_contradictions": 0, "uncertain": 0})
        domain["cases"] += 1
        domain["correct"] += expected == predicted
        domain["false_supports"] += predicted == "supported" and expected != "supported"
        domain["false_contradictions"] += predicted == "contradicted" and expected != "contradicted"
        domain["uncertain"] += predicted == "uncertain"
        if expected != predicted:
            errors.append({"id": case["id"], "domain": case["domain"], "expected": expected,
                           "predicted": predicted, "reason_code": result["reason_code"]})
    total = len(cases)
    false_supports = sum(confusion[label]["supported"] for label in STATUSES if label != "supported")
    false_contradictions = sum(confusion[label]["contradicted"] for label in STATUSES if label != "contradicted")
    supported_total = sum(confusion["supported"].values())
    return {
        "cases": total,
        "correct": correct,
        "accuracy": correct / total if total else None,
        "false_supports": false_supports,
        "false_contradictions": false_contradictions,
        "support_precision": (confusion["supported"]["supported"] / predictions["supported"]
                              if predictions["supported"] else None),
        "support_recall": confusion["supported"]["supported"] / supported_total if supported_total else None,
        "abstention_rate": predictions["uncertain"] / total if total else None,
        "confusion_matrix": confusion,
        "errors": errors,
        "domains": domains,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the checker; report every mismatch without hiding abstentions.")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--cases", type=Path, default=Path(__file__).resolve().parents[1] / "evaluation/cases.json")
    sources.add_argument("--documents", type=Path, help="Document manifest containing reference texts and labeled claims")
    parser.add_argument("--reference", type=Path, help="Use one UTF-8 reference document for every case")
    parser.add_argument("--backend", choices=("rules", "hybrid"), default="rules")
    args = parser.parse_args()
    try:
        if args.documents:
            if args.reference:
                parser.error("--reference cannot be combined with --documents")
            documents = json.loads(args.documents.read_text(encoding="utf-8"))
            cases = [dict(case, id=document["id"] + "_" + case["id"], domain=document["domain"],
                          reference=document["reference"]) for document in documents for case in document["claims"]]
        else:
            cases = json.loads(args.cases.read_text(encoding="utf-8"))
        if args.reference:
            reference = args.reference.read_text(encoding="utf-8-sig")
            cases = [dict(case, reference=reference) for case in cases]
        checker = check_answer
        if args.backend == "hybrid":
            from .semantic import get_engine
            checker = get_engine().check
        report = evaluate(cases, checker=checker)
        report["backend"] = args.backend
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
