"""Report errors as well as successes on the committed, hand-labeled fixture."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .checker import STATUSES, check_answer


def evaluate(cases: list[dict]) -> dict:
    confusion = {label: {predicted: 0 for predicted in STATUSES} for label in STATUSES}
    errors = []
    predictions = Counter()
    correct = 0
    for case in cases:
        expected = case["expected"]
        if expected not in STATUSES:
            raise ValueError(f"Unknown label in {case['id']}: {expected}")
        results = check_answer(case["reference"], case["answer"])
        if len(results) != 1:
            raise ValueError(f"Evaluation case {case['id']} must have one claim.")
        result = results[0]
        predicted = result["verdict"]
        confusion[expected][predicted] += 1
        predictions[predicted] += 1
        correct += expected == predicted
        if expected != predicted:
            errors.append({"id": case["id"], "domain": case["domain"], "expected": expected,
                           "predicted": predicted, "reason_code": result["reason_code"]})
    total = len(cases)
    false_supports = sum(confusion[label]["supported"] for label in STATUSES if label != "supported")
    supported_total = sum(confusion["supported"].values())
    return {
        "cases": total,
        "correct": correct,
        "accuracy": correct / total if total else None,
        "false_supports": false_supports,
        "support_precision": (confusion["supported"]["supported"] / predictions["supported"]
                              if predictions["supported"] else None),
        "support_recall": confusion["supported"]["supported"] / supported_total if supported_total else None,
        "abstention_rate": predictions["uncertain"] / total if total else None,
        "confusion_matrix": confusion,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the checker; report every mismatch without hiding abstentions.")
    parser.add_argument("--cases", type=Path, default=Path(__file__).resolve().parents[1] / "evaluation/cases.json")
    parser.add_argument("--reference", type=Path, help="Use one UTF-8 reference document for every case")
    args = parser.parse_args()
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        if args.reference:
            reference = args.reference.read_text(encoding="utf-8-sig")
            cases = [dict(case, reference=reference) for case in cases]
        report = evaluate(cases)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
