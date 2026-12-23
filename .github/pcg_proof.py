"""Publish PCG execution evidence using trusted default-branch code and GitHub metadata."""

import http.client
import json
import os
import re
import sys
from pathlib import Path

REPO = "MatthiasBurger-Coder/Tiny-Swarm-World"
CONTEXT = "PCG / verified execution"
CALLER = ".github/workflows/pcg.yml"
WORKFLOW_ID = 465333549
JOB = "architecture / Template integrity and secrets"
STEP = "Evaluate untrusted request using the reviewed binding"
PROTECTED = {CALLER, ".github/workflows/pcg-proof.yml", ".github/pcg_proof.py"}


def api(path, body=None):
    connection = http.client.HTTPSConnection("api.github.com", timeout=20)
    try:
        connection.request(
            "GET" if body is None else "POST",
            f"/repos/{REPO}/{path}",
            body=None if body is None else json.dumps(body),
            headers={
                "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "pcg-execution-proof",
            },
        )
        response = connection.getresponse()
        if response.status != (200 if body is None else 201):
            raise RuntimeError(f"GitHub API status {response.status}")
        return json.load(response)
    finally:
        connection.close()


def approved_workflow():
    # The reviewed caller is the single source of the immutable evaluator pin.
    prefix = f"{REPO}/.github/workflows/guard.yml@"
    pins = re.findall(r"^\s*uses:\s*" + re.escape(prefix) + r"([a-f0-9]{40})\s*$",
                      Path(CALLER).read_text(encoding="utf-8"), flags=re.MULTILINE)
    if len(pins) != 1:
        raise ValueError("Invalid trusted caller")
    return prefix + pins[0], pins[0]


def execution_error(run, jobs, approved):
    if (run["workflow_id"] != WORKFLOW_ID or run["path"] != CALLER
            or run["event"] != "pull_request" or run["repository"]["full_name"] != REPO):
        return "Unexpected caller identity"
    if jobs["total_count"] != 1 or len(jobs["jobs"]) != 1:
        return "Expected one guard job"
    job = jobs["jobs"][0]
    if (job["run_id"], job["run_attempt"], job["head_sha"]) != (
            run["id"], run["run_attempt"], run["head_sha"]):
        return "Job belongs to a different attempt"
    if job["status"] != "completed" or job["conclusion"] != "success":
        return "Guard job skipped or unsuccessful"
    refs = run.get("referenced_workflows") or []
    if len(refs) != 1 or (refs[0]["path"], refs[0]["sha"]) != approved:
        return "Unapproved reusable workflow revision"
    if job["name"] != JOB or run["status"] != "completed" or run["conclusion"] != "success":
        return "Guard run incomplete or unsuccessful"
    steps = [s for s in job["steps"] if s["name"] == STEP]
    if len(steps) != 1 or steps[0]["status"] != "completed" or steps[0]["conclusion"] != "success":
        return "Guard evaluation missing or unsuccessful"
    return None


def current_pr(run, request):
    # Do not rely on workflow_run.pull_requests, which can be empty for forks.
    matches = []
    for page in range(1, 11):
        entries = request(f"pulls?base=main&state=open&per_page=100&page={page}")
        for pr in entries:
            head = pr["head"]
            if (head["sha"] == run["head_sha"] and head["ref"] == run["head_branch"]
                    and head["repo"]["id"] == run["head_repository"]["id"]):
                matches.append(pr["number"])
        if len(entries) < 100:
            break
    else:
        raise ValueError("Incomplete pull request inventory")
    if len(matches) != 1 or type(matches[0]) is not int:
        raise ValueError("No unique open pull request for this head")
    return matches[0]


def policy_changed(number, request):
    for page in range(1, 31):
        files = request(f"pulls/{number}/files?per_page=100&page={page}")
        if any(f["filename"] in PROTECTED or f.get("previous_filename") in PROTECTED for f in files):
            return True
        if len(files) < 100:
            return False
    raise ValueError("Incomplete changed file inventory")


def verify(event, request=api):
    trigger = event["workflow_run"]
    rid, attempt, sha = trigger["id"], trigger["run_attempt"], trigger["head_sha"]
    if (event["repository"]["full_name"] != REPO or trigger["event"] != "pull_request"
            or type(rid) is not int or type(attempt) is not int or not re.fullmatch("[a-f0-9]{40}", sha)):
        raise ValueError("Unexpected event")
    path = f"actions/runs/{rid}"
    run = request(path)
    if (run["id"], run["run_attempt"], run["head_sha"]) != (rid, attempt, sha):
        raise ValueError("Superseded or mismatched run")
    number = current_pr(run, request)
    jobs = request(f"{path}/attempts/{attempt}/jobs?per_page=100")
    error = execution_error(run, jobs, approved_workflow())
    if not error and policy_changed(number, request):
        error = "Guard policy changes require separate review"

    # Never let a superseded completion publish against a newer request.
    pr = request(f"pulls/{number}")
    latest = request(path)
    if (pr["state"] != "open" or pr["head"]["sha"] != sha or pr["base"]["ref"] != "main"
            or latest["head_sha"] != sha or latest["run_attempt"] != attempt
            or latest["status"] != "completed"):
        raise ValueError("Superseded pull request or attempt")
    description = error or "Pinned guard and evaluation step succeeded"
    request(f"statuses/{sha}", {
        "context": CONTEXT,
        "state": "failure" if error else "success",
        "description": description,
        "target_url": f"https://github.com/{REPO}/actions/runs/{rid}/attempts/{attempt}",
    })
    print(description)
    return int(bool(error))


if __name__ == "__main__":
    try:
        sys.exit(verify(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, http.client.HTTPException):
        sys.exit("PCG execution evidence unavailable or superseded. No approval published.")
