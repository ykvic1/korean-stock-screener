"""Best-effort, read-only Pages request diagnostics. Never decides to deploy."""
import argparse
import json
import os
import re
import subprocess

PAGES_PATH = "dynamic/pages/pages-build-deployment"

def read_json(*command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=4, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None

def sha_or_unknown(value):
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) else "unknown"

def snapshot(repo, expected, read=read_json):
    remote = read("gh", "api", f"repos/{repo}/git/ref/heads/main")
    remote_head = sha_or_unknown((remote.get("object") or {}).get("sha")) if isinstance(remote, dict) else "unknown"
    payload = read("gh", "api", f"repos/{repo}/actions/runs?head_sha={expected}&per_page=100") if expected != "unknown" else None
    runs = payload.get("workflow_runs") if isinstance(payload, dict) else None
    known = []
    if isinstance(runs, list):
        for run in runs:
            if not isinstance(run, dict) or run.get("path") != PAGES_PATH or run.get("head_sha") != expected:
                continue
            known.append({k: run.get(k) for k in ("id", "status", "conclusion")})
    return {"remote_main": remote_head, "same_head_pages": known if isinstance(runs, list) else None,
            "query_scope": "first_page_only"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("before", "after"))
    p.add_argument("reason", choices=("score_changed", "score_recovery", "rank_changed"))
    p.add_argument("--post-result", choices=("accepted", "failed"))
    args = p.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        expected = sha_or_unknown(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=4).strip())
    except (OSError, subprocess.SubprocessError):
        expected = "unknown"
    record = {"phase": args.phase, "reason": args.reason, "workflow": os.getenv("GITHUB_WORKFLOW"),
              "run": os.getenv("GITHUB_RUN_ID"), "attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
              "event": os.getenv("GITHUB_EVENT_NAME"), "parent_run": os.getenv("PAGES_PARENT_RUN") or None,
              "expected_local_head": expected, "post_result": args.post_result}
    record.update(snapshot(repo, expected))
    # Only whitelisted metadata; never headers, tokens, full event or API bodies.
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
        out.write("\nPages request diagnostic: " + json.dumps(record, ensure_ascii=True) + "\n")

if __name__ == "__main__":
    main()
