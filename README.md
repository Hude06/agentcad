# agentcad

CAD built for AI agents, focused on 3D printing.

> Status: early planning. Nothing to install yet.

## Why

Agents can write geometry code fine. What they can't do is tell whether the part is right. OpenSCAD and GUI CAD tools assume a human is looking at a preview. agentcad gives the agent ways to measure, test and see its own work, the way tests catch mistakes in code.

## How it works

1. **Write checks first.** For example: walls ≥ 1.2mm, lid clears base by 0.2mm, holes 40mm apart, nothing overlaps, fits on the bed.
2. **Model in Python.** Built on [build123d](https://github.com/gumyr/build123d) and the OpenCascade engine, so geometry is exact and exports to STEP.
3. **Run `agentcad check`.** The agent gets JSON pass/fail results with reasons, and fixes the model until everything passes.
4. **Review renders.** Labeled multi-view images and cross-sections the agent (or you) can look at.
5. **Export** to 3MF, STL or STEP.

## Planned commands

```
agentcad new bracket          # starter file with a checks section
agentcad check bracket.py     # run checks → JSON pass/fail + why
agentcad inspect bracket.py   # numbers: size, walls, overhangs, features
agentcad render bracket.py    # labeled views + cross-sections (PNG)
agentcad export bracket.py    # 3MF / STL / STEP
```

## Planned features

- **Print checks:** wall thickness, overhangs, bridge length, bed fit, first-layer contact, details below nozzle size, undersized holes, interference between parts.
- **Printer and material profiles:** `--printer bambu-x1 --material petg` sets bed size and clearances.
- **Parts library:** metric screws, nuts and nut traps, heat-set inserts, magnets, bearings, snap fits, living hinges.
- **Named features:** refer to `bracket.mount_hole[2]` or `boss.top` instead of raw coordinates.
- **Clear errors:** point at the source line and feature, not a geometry engine failure.
- **Agent skill:** a Claude Code skill (usable by other agents) that teaches the loop: requirements → checks → model → check → fix → render.

## Roadmap

- [ ] Benchmark: a set of part requests to measure how often agents produce passing parts, with agentcad versus plain OpenSCAD
- [ ] `check` and `render` commands
- [ ] ~10 core print checks
- [ ] Fastener and insert library (M2–M5)
- [ ] Agent skill
- [ ] Example parts: enclosure, bracket, hinge, snap-fit box

## License

MIT
