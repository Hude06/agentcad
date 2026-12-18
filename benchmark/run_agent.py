"""Run a coding agent on every benchmark task, then score the results.

    # Claude Code with the agentcad skill
    uv run python benchmark/run_agent.py --name claude-skill -- claude -p --permission-mode acceptEdits

The agent command gets the task prompt on stdin and runs inside runs/<name>/<task>/, a fresh
directory. It must leave <task>.py there. Hidden checks are never copied into that directory.
Each run costs real tokens: start with --task spacer.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import time

from score import TASKS, score_task

INSTRUCTIONS = """

---
Write the model as `{task}.py` in the current directory using agentcad (Python, build123d).
Run `agentcad skill print` first if you do not know agentcad. Verify it with `agentcad check {task}.py`
and look at `agentcad render {task}.py` before you finish.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="Run name, output goes to runs/<name>/")
    ap.add_argument("--task", action="append")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--no-instructions", action="store_true", help="Send only the task prompt (baseline).")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="Agent command after --")
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        ap.error("give the agent command after --")
    root = os.path.join(os.path.dirname(TASKS), "..", "runs", a.name)
    root = os.path.abspath(root)
    tasks = a.task or sorted(d for d in os.listdir(TASKS) if os.path.isdir(os.path.join(TASKS, d)))
    for t in tasks:
        wd = os.path.join(root, t)
        os.makedirs(wd, exist_ok=True)
        prompt = open(os.path.join(TASKS, t, "prompt.md")).read()
        if not a.no_instructions:
            prompt += INSTRUCTIONS.format(task=t)
        t0 = time.time()
        with open(os.path.join(wd, "agent.log"), "w") as log:
            try:
                subprocess.run(cmd, input=prompt, text=True, cwd=wd, stdout=log, stderr=subprocess.STDOUT,
                               timeout=a.timeout)
            except subprocess.TimeoutExpired:
                log.write("\n[timeout]\n")
        r = score_task(root, t)
        print(f"{r['status'].upper():12} {t:16} {time.time() - t0:6.0f}s")
    print(f"\nscore: uv run python benchmark/score.py {root}")


if __name__ == "__main__":
    main()
