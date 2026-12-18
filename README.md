# agentcad

CAD built for AI agents, for 3D printing.

Agents can write geometry code, but they can't see the result, so they can't tell whether a part is right. agentcad gives them a way to check: you write requirements as checks, `agentcad check` measures the real geometry against them, and renders and cross-sections show the agent what it built. It works like unit tests for physical parts.

```
$ agentcad check enclosure.py
agentcad check enclosure.py  [prusa-mk4, pla]  parts: box, lid
FAIL  lid: min wall  = 0.704  (want >= 1.6)  @enclosure.py:33
      wall is 0.704 mm at [-34.1, -20.09, 25.0]; thicken it or remove the sliver
FAIL  lid: overhangs  = 2  (want 0 regions over 50 deg)  @enclosure.py:35
      2 region(s) need support; largest 3065.78 mm2 unsupported_ceiling at [0, 0, 27.0] (90.0 deg) ...
FAIL  lid ↔ box: clearance  = 0  (want 0.17..0.23)  @enclosure.py:37
16 pass, 3 fail, 0 warn, 0 error  (1.42s)
```

That's real output from an early draft of [examples/enclosure.py](examples/enclosure.py). The draft had a sliver in the lid lip, no print orientation for the lid, and a clearance requirement that measured the wrong surfaces. After fixing them, all 20 checks pass.

| `agentcad render examples/bearing_block.py` | `agentcad render examples/enclosure.py --section x=28` |
|---|---|
| ![bearing block views](docs/images/bearing_block-views.png) | ![enclosure cross-section](docs/images/enclosure-section-x28.png) |

## Install

Requires Python 3.12+.

```bash
uv tool install git+https://github.com/Hude06/agentcad    # or: pipx install git+https://...
agentcad skill install                                     # teaches Claude Code the workflow
```

Other agents (Codex, Cursor, Aider) can read the same instructions from `agentcad skill print` or [AGENTS.md](AGENTS.md).

## The workflow

1. **Write requirements first.** Size, holes, fits, wall thickness, overhangs. Each one is a `require.*` call.
2. **Model in Python** with [build123d](https://github.com/gumyr/build123d). It uses OpenCascade, so geometry is exact and you can export STEP.
3. **`agentcad check part.py`**: pass or fail with measured values and the source line. Exit code 0 means pass, 1 means a check failed, 2 means the model itself errored.
4. **`agentcad render part.py --problems --section z=5`**: labelled orthographic views with dimensions, failing locations marked in red, and cross-sections on a mm grid.
5. **`agentcad export part.py -f 3mf,step`**: writes each part in its print orientation. It refuses to export while checks fail.

```python
from build123d import *
import agentcad as ac
from agentcad import lib, require

ac.printer("bambu-x1", material="petg")

W, D, T = 60.0, 40.0, 5.0
require.size("plate", x=W, y=D, z=T)
require.min_wall("plate")
require.max_overhang("plate")
require.hole("plate", lib.clearance_d("M3"), at=(-20, 0), axis="z")

plate = Box(W, D, T, align=(Align.CENTER, Align.CENTER, Align.MIN))
plate -= Pos(-20, 0, T) * lib.clearance_hole("M3", depth=T)
ac.part("plate", plate)
```

## Commands

| command | what it does |
|---|---|
| `agentcad new NAME` | starter model file with a requirements section |
| `agentcad check FILE` | runs every requirement; `--json`, `-q`, `--with extra_checks.py` |
| `agentcad inspect FILE` | JSON: size, volume, mass, holes, thinnest wall, overhangs, bed contact, features |
| `agentcad render FILE` | PNG views (`--view iso,front,top,right`), `--section z=5`, `--problems` |
| `agentcad export FILE` | `-f 3mf,stl,step`, parts laid out in print orientation |
| `agentcad diff OLD NEW` | what changed between two versions: size, volume, holes, walls, features |
| `agentcad info [printers\|materials\|screws\|inserts\|bearings\|profile]` | reference tables |
| `agentcad skill install` / `print` | the agent skill |

## Checks

| | |
|---|---|
| `size` | bounding box, exact or min/max per axis |
| `min_wall` | thinnest wall, measured by casting rays through the part |
| `max_overhang` | faces that need support in print orientation; spans held by walls on both sides pass as bridges, short lips pass as small |
| `min_bed_contact`, `fits_bed`, `max_mass` | printability |
| `hole` | a real hole of a given diameter exists at a given position and axis (teardrops count) |
| `distance` | between named features; uses axis-to-axis distance when the axes are parallel |
| `clearance` | smallest gap between parts, optionally limited to a region |
| `gap` | the gap over every facing surface, so a fit that's right on one side and loose on another fails |
| `contact` | one part rests on another without overlapping |
| `no_overlap` | parts don't intersect |
| `swing`, `slide` | a hinge, lid or drawer moves through its full range without hitting anything |
| `angle` | a flat face is at a given angle |
| `bending` | rough bending stress at a cross-section, weaker when the layers would peel apart |
| `keep_out` | no material inside a region (cavity, PCB space, tool access) |
| `that` | your own check as a Python function |

Every model also gets automatic checks: each part must be one valid solid, printed parts must fit the bed (and on one plate together), and each declared hole feature must exist in the geometry.

## Printing knowledge built in

- **Printer profiles**: Bambu, Prusa, Creality and Voron, with their bed sizes. Material profiles set density, overhang limit, minimum wall and fits.
- **Fits**: `ac.fit("press" | "snug" | "slip" | "loose")` gives the per-side clearance for the active material.
- **Hardware library**: metric screws M2–M6 (clearance and tap holes, socket and countersunk heads, nut traps), heat-set inserts with boss sizes, 17 common bearings, magnet pockets, snap hooks, printed ISO threads (bolts and nuts that mesh), and teardrop holes for horizontal holes that print without support.
- **Hole compensation**: printed holes come out small, so library holes add the profile's `hole_comp`.
- **Print orientation**: model parts in their assembled position and pass `print_rot` for how each one sits on the bed. Print checks and exports use the print orientation. Reported locations stay in model coordinates.
- **Print-in-place**: parts that share a `group=` export as one object in their assembled positions, so hinges and captive pins come out working.

## Benchmark

[benchmark/](benchmark/) has 5 design tasks with hidden checks: spacer, NEMA 17 mount, Raspberry Pi plate, box with lid, and rod hook. Each also has a reference solution. Use it to measure how often an agent produces a correct part:

```bash
uv run python benchmark/score.py benchmark/reference          # 5/5
uv run python benchmark/run_agent.py --name claude-skill -- claude -p --permission-mode acceptEdits
```

## Status

Version 0.1, early. Things that work: everything above, 26 tests, 3 examples and 5 benchmark references, all passing. Planned next:

- snap fits and living hinges in the library
- printed thread profiles
- an OpenSCAD baseline for the benchmark
- an optional MCP server wrapper
- slicer integration for real print time and filament estimates

## Development

```bash
git clone https://github.com/Hude06/agentcad && cd agentcad
uv sync
uv run pytest
uv run agentcad check examples/bracket.py
```

## License

MIT
