from __future__ import annotations
import argparse
import json
from pathlib import Path
import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--dataset", default="evaluations/dataset.jsonl")
    parser.add_argument("--output", default="evaluations/results.json")
    args = parser.parse_args()

    cases = [
        json.loads(line)
        for line in Path(args.dataset).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    results = []
    with httpx.Client(timeout=180) as client:
        for case in cases:
            response = client.post(
                f"{args.base_url}/answers/grounded",
                json={
                    "question": case["question"],
                    "user_access": case["user_access"],
                    "top_k": 5,
                },
            )
            response.raise_for_status()
            answer = response.json()
            supported = bool(answer.get("supported"))
            citations = answer.get("citations", [])
            expected_supported = case["expected_behavior"] != "abstain_when_no_approved_evidence"
            results.append({
                **case,
                "actual_supported": supported,
                "citation_count": len(citations),
                "pass": (
                    (supported and len(citations) > 0)
                    if expected_supported else not supported
                ),
                "response": answer,
            })

    output = {
        "total": len(results),
        "passed": sum(item["pass"] for item in results),
        "failed": sum(not item["pass"] for item in results),
        "results": results,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({k: output[k] for k in ("total", "passed", "failed")}, indent=2))


if __name__ == "__main__":
    main()
