from __future__ import annotations
import argparse
import json
import sys
import httpx


def main():
    parser = argparse.ArgumentParser(
        description="CLI for the Banking Complaint Resolution Sprint 3 workflow"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="Start complaint investigation")
    start.add_argument("--complaint-id", type=int, required=True)
    start.add_argument("--actor-id", required=True)
    start.add_argument("--actor-role", choices=["analyst", "supervisor"], required=True)
    start.add_argument("--proposed-amount", type=float)

    resume = sub.add_parser("resume", help="Resume a paused human review")
    resume.add_argument("--thread-id", required=True)
    resume.add_argument("--actor-id", required=True)
    resume.add_argument("--actor-role", choices=["analyst", "supervisor"], required=True)
    resume.add_argument("--decision", choices=["approve", "reject", "escalate"], required=True)
    resume.add_argument("--rationale", default="")

    args = parser.parse_args()
    headers = {
        "X-Actor-ID": getattr(args, "actor_id"),
        "X-Actor-Role": getattr(args, "actor_role"),
    }

    if args.command == "start":
        payload = {"complaint_id": args.complaint_id}
        if args.proposed_amount is not None:
            payload["proposed_amount"] = args.proposed_amount
        url = f"{args.base_url}/agent/workflows"
    else:
        payload = {"decision": args.decision, "rationale": args.rationale}
        url = f"{args.base_url}/agent/workflows/{args.thread_id}/resume"

    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=300)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        print(f"Workflow request failed: {exc}", file=sys.stderr)
        if getattr(exc, "response", None) is not None:
            print(exc.response.text, file=sys.stderr)
        raise SystemExit(1)

    print(json.dumps(response.json(), indent=2))


if __name__ == "__main__":
    main()
