# agentcad benchmark

Design tasks with **hidden** checks. An agent sees only `tasks/<name>/prompt.md`. The scorer
runs `tasks/<name>/checks.py` against the agent's model. A task counts as solved only if every hidden check passes.

| task | tests |
|---|---|
| spacer | basic hole and size |
| nema17_mount | hole patterns, clearance for a boss |
| pi_plate | heat-set insert standoffs, insert depth |
| box_with_lid | two-part fit (0.2 mm), print orientation, cavity size |
| rod_hook | horizontal holes (teardrops), cradle clearance, no supports |

`reference/` has one passing solution per task, which proves each task is solvable.

```bash
uv run python benchmark/score.py benchmark/reference
uv run python benchmark/run_agent.py --name my-run --task spacer -- claude -p --permission-mode acceptEdits
uv run python benchmark/score.py runs/my-run
```

To add a task, write `prompt.md` with exact conventions (part names, origin, axes) so the
checks can measure positions. Then write `checks.py` and add a reference solution that passes.
