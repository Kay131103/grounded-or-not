import argparse
import json
from pathlib import Path

from .checker import STATUSES, check_answer


def main() -> int:
    parser = argparse.ArgumentParser(description="Check answer claims against a reference policy. Outputs JSON.")
    parser.add_argument("--reference", required=True, type=Path, help="UTF-8 reference file")
    parser.add_argument("--answer", required=True, type=Path, help="UTF-8 answer file")
    parser.add_argument("--fail-on-unsupported", action="store_true", help="Exit 1 if any claim is not supported")
    parser.add_argument("--backend", choices=("rules", "hybrid"), default="rules", help="Optional hybrid backend requires a downloaded local NLI model")
    args = parser.parse_args()
    try:
        checker = check_answer
        if args.backend == "hybrid":
            from .semantic import get_engine
            checker = get_engine().check
        results = checker(args.reference.read_text(encoding="utf-8-sig"), args.answer.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, RuntimeError) as error:
        parser.exit(2, f"Error: {error}\n")
    counts = {status: sum(r["verdict"] == status for r in results)
              for status in STATUSES}
    print(json.dumps({"summary": counts, "claims": results}, indent=2, ensure_ascii=True))
    return int(args.fail_on_unsupported and counts["supported"] != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
