"""Score a folder of solutions against the hidden benchmark checks.

    uv run python benchmark/score.py benchmark/reference
    uv run python benchmark/score.py runs/claude-with-skill --json

A solution for task ``<name>`` is ``<dir>/<name>.py`` or ``<dir>/<name>/<name>.py``.
Only the hidden checks in ``tasks/<name>/checks.py`` count; the solution's own requirements are ignored.
A task passes when every hidden check passes and the model runs.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = os.path.join(HERE, "tasks")


def find_solution(root: str, task: str) -> str | None:
    for cand in (os.path.join(root, f"{task}.py"), os.path.join(root, task, f"{task}.py")):
        if os.path.exists(cand):
            return cand
    return None


def score_task(root: str, task: str) -> dict:
    sol = find_solution(root, task)
    if not sol:
        return {"task": task, "status": "missing", "passed": 0, "total": None}
    checks = os.path.join(TASKS, task, "checks.py")
    p = subprocess.run([sys.executable, "-m", "agentcad.cli", "check", sol, "--with", checks, "--no-own", "--json"],
                       capture_output=True, text=True, timeout=600)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"task": task, "status": "crash", "stderr": p.stderr[-2000:]}
    if "model_error" in data:
        return {"task": task, "status": "model_error", "error": data["model_error"]}
    hidden = [r for r in data["results"] if r.get("origin") not in ("auto",)]
    auto = [r for r in data["results"] if r.get("origin") == "auto"]
    ok = all(r["status"] == "pass" for r in hidden) and all(r["status"] in ("pass", "warn") for r in auto)
    return {
        "task": task,
        "status": "pass" if ok else "fail",
        "passed": sum(r["status"] == "pass" for r in hidden),
        "total": len(hidden),
        "failures": [{"check": r["check"], "message": r.get("message")} for r in data["results"]
                     if r["status"] in ("fail", "error")],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("solutions")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--task", action="append", help="Only these tasks.")
    a = ap.parse_args()
    tasks = a.task or sorted(d for d in os.listdir(TASKS) if os.path.isdir(os.path.join(TASKS, d)))
    rows = [score_task(a.solutions, t) for t in tasks]
    solved = sum(r["status"] == "pass" for r in rows)
    if a.json:
        print(json.dumps({"solved": solved, "tasks": len(rows), "results": rows}, indent=1))
        return
    for r in rows:
        detail = f"{r['passed']}/{r['total']} checks" if r.get("total") else ""
        print(f"{r['status'].upper():12} {r['task']:16} {detail}")
        for f in r.get("failures", [])[:5]:
            print(f"    - {f['check']}: {f['message']}")
        if r["status"] == "model_error":
            print(f"    - {r['error'].get('error')}: {r['error'].get('message')}")
    print(f"\nsolved {solved}/{len(rows)}")


if __name__ == "__main__":
    main()
