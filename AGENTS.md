# Instructions for AI agents

## Using agentcad to design a part

Run `agentcad skill print` and follow it. In short: write `require.*` checks first, model with
build123d, loop on `agentcad check` until it passes, look at `agentcad render --problems --section ...`,
then `agentcad export`.

## Working on this repo

- `src/agentcad/`: `require.py` (checks), `analysis.py` (measurements), `lib.py` (hardware),
  `profiles.py` (printers/materials), `render.py`, `inspection.py` (inspect/export/diff),
  `runner.py` (loads model files, maps errors to lines), `cli.py`.
- `src/agentcad/skill/SKILL.md` ships in the package. Update it when the API changes.
- Every new check needs a test that **fails** on bad geometry, not just one that passes on good geometry.
- `uv run pytest` must pass. Examples (`examples/`) and benchmark references must keep passing.
- Units are mm, z is up, and locations in reports are in model coordinates.
