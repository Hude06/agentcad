---
name: agentcad
description: Design dimensionally accurate 3D-printable parts with the agentcad CLI (Python, build123d, exact B-rep). Use when asked to model, design, CAD, or 3D print a part, bracket, enclosure, mount, case, adapter, jig, or any physical object, or to export STL/3MF/STEP.
---

# agentcad: CAD for agents, built for 3D printing

You cannot see a model while you write it. agentcad lets you **verify** it instead:
requirements become checks, checks give numbers, renders and sections show you the shape.
Never call a part done until `agentcad check` passes and you have looked at a render.

## The loop

1. **Requirements first.** Turn the request into numbers: overall size, hole sizes and positions,
   fits to other parts, screw/insert/bearing types, printer and material. Ask only if a number
   is truly unknowable; otherwise pick a sensible value and say so.
2. `agentcad new <name>`: creates `<name>.py` from a template.
3. Write `require.*` calls **before** geometry. Each requirement is one testable sentence.
4. Write geometry with build123d. Name every important dimension as a parameter at the top.
5. `agentcad check <name>.py`: fix every FAIL. Exit 0 = pass, 1 = fail, 2 = model error (line + hint).
6. `agentcad render <name>.py --problems --section z=<h>`: **open the PNGs and look.** Check what
   the numbers can't: is this the shape that was asked for? Sections show hidden walls, gaps and holes.
7. `agentcad export <name>.py -f 3mf,step`: refuses to export while checks fail. All printed
   parts go in one 3MF if they fit on the bed together; otherwise use `--separate`.

Use `agentcad inspect <file>` (JSON: size, mass, holes, thinnest wall, overhangs) when you need
facts about the model, and `agentcad diff old.py new.py` to review a change.

## Model file shape

```python
from build123d import *
import agentcad as ac
from agentcad import lib, require

ac.printer("bambu-x1", material="petg")        # `agentcad info printers`

W, D, T = 60.0, 40.0, 5.0                       # parameters, mm
require.size("plate", x=W, y=D, z=T)
require.min_wall("plate")                       # default: profile minimum
require.max_overhang("plate")                   # default: material limit
require.hole("plate", lib.clearance_d("M3"), at=(-20, 0), axis="z")

plate = Box(W, D, T, align=(Align.CENTER, Align.CENTER, Align.MIN))
plate -= Pos(-20, 0, T) * lib.clearance_hole("M3", depth=T)
ac.feature("plate.hole_l", at=(-20, 0, T), axis="z", diameter=lib.clearance_d("M3"))
ac.part("plate", plate)
```

- `ac.part(name, shape, print_rot=(180,0,0))`: register each output part **in assembly position**.
  `print_rot` = how it sits on the bed; print checks and exports use that orientation.
  `printed=False` for bought hardware shown in the assembly.
- **Print-in-place** (hinges, captive pins, chains): register each moving piece as its own part with
  the same `group="hinge"`. A group prints as one object and keeps its assembly positions; checks still
  run per piece. Don't fuse moving pieces, and don't put them in one `Compound` part.
- `ac.feature("part.name", at=, axis=, diameter=)`: names a hole/point. With axis+diameter,
  check verifies a real hole exists there. Use refs in `require.distance`.
- `ac.fit("press"|"snug"|"slip"|"loose")`: per-side clearance for the material (values differ per
  material: `agentcad info materials`). If the request states a clearance, use that exact number.
- `ac.profile()`: nozzle, bed, `hole_comp` (added to the **diameter**, not per side), `min_wall`.
- `ac.print_up(print_rot)`: the model-space direction that is up on the printer. Aim teardrop tips at it.
- `ac.section_props(shape, "z=12")`: area, centroid, second moments and `S_min_mm3` of a cut.
  Bending stress (MPa) = moment (N·mm) / S_min.
- Bought parts (rod, PCB, bearing, motor) can be modelled as `ac.part(..., printed=False)` so
  `clearance` / `no_overlap` / `keep_out` can test fits against them.
- All reported locations (`at`, region centers) are **model coordinates**, even for rotated parts.

## Requirements (`from agentcad import require`)

| call | checks |
|---|---|
| `size(p, x=, y=, z=, tol=, max=(..), min=(..))` | bounding box |
| `min_wall(p, mm=None, ignore=[box, ...])` | thinnest wall between faces within 45° of parallel (sharp corners and thread teeth are tips, not walls). `ignore` skips boxes that are thin on purpose: thread run-outs, living hinges |
| `max_overhang(p, deg=None, max_bridge=10, ledge=1.0)` | faces steeper than `deg` in print orientation. Pass if held on two opposite sides with span ≤ `max_bridge` (bridge), or sticking out ≤ `ledge` mm from a wall (thread flanks, short lips) |
| `min_bed_contact(p, mm2)` | flat area on the bed |
| `fits_bed(p=None)` | printer build volume (also automatic) |
| `hole(p, d, at=(x,y) or (x,y,z), axis=, count=, tol=)` | a real hole of that diameter exists |
| `distance("p.f1", "p.f2", mm, tol=)` | feature to feature (axis to axis if parallel) |
| `clearance(a, b, mm, tol= / min= / max=, within=((x0,y0,z0),(x1,y1,z1)))` | the **single smallest** gap; `within` limits it to a region. 0 passes when `min=0` |
| `gap(a, b, min, max, within=, reach=)` | the gap over **every facing surface** of `a`: use this for fits (lid in groove, pin in hole). Catches a lid that is right on one side and rattles on the other |
| `contact(a, b, within=)` | `a` touches `b` without overlapping (a phone resting on a stand) |
| `no_overlap(*parts)` | parts don't intersect (no args: all pairs) |
| `swing(p, against, axis, (a0, a1), step=5, min_gap=0)` | `p` rotates a0..a1 deg about `axis` without hitting `against`. `axis` = feature ref (`"base.hinge"`) or `((x,y,z), "x")`. Hinges, lids, levers |
| `slide(p, against, direction, mm, step=1)` | `p` moves `mm` along `direction` without hitting: drawers, sliding lids, rails |
| `angle(p, at=(x,y,z), deg, tol=0.5, ref="horizontal"\|"vertical")` | the flat face nearest `at` is at that angle (model coords) |
| `bending(p, at="z=12", force=N, lever=mm \| moment=N·mm, safety=2)` | rough bending stress at a cross-section vs material strength. Knows when the section lies flat in print orientation (layers peel apart, about half as strong) |
| `keep_out(p, ((x0,y0,z0),(x1,y1,z1)))` | no material in a region: cavity size, PCB space, tool access |
| `max_mass(p, grams)` | material mass |
| `that(label, fn)` | custom: `fn(model)` returns bool or (bool, measured) |

Automatic: every part is one valid solid, printed parts fit the bed, all printed objects fit on one
plate (warning), declared hole features exist.

Custom checks get the model: `model.get_part("name").shape` (build123d shape, model pose),
`.print_shape` (as it sits on the bed), `model.get_feature("part.name").at`, `model.profile`
(`.bed`, `.nozzle`, `.hole_comp`, `.min_wall`, `.mat.max_overhang`). Measure the geometry inside
`fn`, e.g. a face angle from `shape.faces()`, rather than restating your parameters: a check that
only re-reads a constant can never fail.

## Hardware library (`from agentcad import lib`)

Cutters start at z=0 and go **down**; place with `Pos(x, y, top_z) * cutter` and subtract.

Two diameters, never mix them up:
- **Cutters take the nominal size** and add `hole_comp` themselves (printed holes shrink):
  `lib.hole(5, ...)`, `lib.teardrop_hole(lib.screw("M4").clearance["normal"], ...)`.
- **Checks and features take the cut size**: `lib.clearance_d("M3")`, `lib.hole_d(5)`,
  `lib.insert("M3").hole_d` (inserts get no compensation) in `require.hole` / `ac.feature`.
- Passing `clearance_d(...)` to a cutter compensates twice; `require.hole` then says so.

`agentcad info screws|inserts|bearings`.

- `lib.clearance_hole("M3", depth, fit="normal", head=None|"socket"|"countersunk")`
- `lib.tap_hole("M3", depth)`: screw threads into plastic
- `lib.insert_hole("M3")` + `lib.insert_boss_d("M3")`: heat-set insert and boss diameter
- `lib.nut_trap("M3", depth=None, screw_depth=0)`
- `lib.bearing_pocket("608", fit="press", through=0)`
- `lib.magnet_pocket(d, h)`
- `lib.teardrop_hole(d, length, axis="y", point=ac.print_up(PRINT_ROT))`: **any hole that is horizontal
  while printing**. Runs `length` along `axis` from the origin; tip faces `point`. Prints without support.
- `lib.hole(d, depth)`: plain hole
- `lib.thread("M12", length)`: printed ISO thread to **add** (bolt; stands on z=0, lead-in chamfer
  on top). `lib.thread("M12", h, internal=True)`: cutter for a threaded hole. Cut
  `lib.thread_countersink("M12")` at both ends of the hole **before** the thread. Radial clearance
  defaults to `fit("slip")` per side. To mesh a bolt and nut in an assembly, turn one by
  `lib.thread_turn(dz, "M12")`, where `dz` = how far its thread's z=0 sits above the other's after every
  `Pos`. Check the fit with `require.gap(nut, bolt, ..., within=)` and `no_overlap`. Thread run-outs are
  thin wedges: `require.min_wall(p, ignore=<thread zone>)`. M6 and below: prefer inserts.
- `lib.snap_hook(length, thickness, width, undercut)`: cantilever snap hook to **add** (stands on z=0,
  catch sticks out +x). Check `lib.snap_strain(length, thickness, undercut) <= ac.profile().mat.max_strain`
  in a `require.that`. Print the beam lying along the bed.
- data: `lib.screw("M3").clearance["normal"]`, `.tap`, `.shcs_head_d`, `.nut_af`; `lib.insert("M3").hole_d`; `lib.bearing("608").od`

## build123d essentials (algebra mode)

- `Box(x, y, z, align=(Align.CENTER, Align.CENTER, Align.MIN))`: MIN on z puts it on z=0.
- `Cylinder(r, h, align=...)`, `Cone(r1, r2, h)`, `Sphere(r)`, `Torus(R, r)`
- 2D: `Rectangle`, `RectangleRounded(w, h, r)`, `Circle`, `Polygon((x,y), ..., align=None)`, `SlotOverall(l, w)`, `RegularPolygon(r, n)`
- `extrude(sketch, h)`, `extrude(Plane.XY.offset(z) * sketch, h)`, `revolve`, `loft`, `sweep`
- Boolean: `a + b`, `a - b`, `a & b`. Placement: `Pos(x, y, z) * s`, `Rot(rx, ry, rz) * s` (degrees).
- Edges: `fillet(s.edges().filter_by(Axis.Z), radius=2)`, `chamfer(s.edges().group_by(Axis.Z)[-1], 1)`.
  Select with `.filter_by(Axis.Z|GeomType.CIRCLE)`, `.group_by(Axis.Z)[-1]` (top), `.sort_by(Axis.X)`.
- Planes and their local 2D axes (sketch x, sketch y → world): `Plane.XY` x→X, y→Y, normal +Z;
  `Plane.XZ` x→X, y→Z, normal **-Y**; `Plane.YZ` x→Y, y→Z, normal +X. `Plane.XY.offset(5)`.
- Fillet **before** cutting features through the filleted edges. Big fillets fail: the error says so.
- `Polygon` points must go **counter-clockwise**. A clockwise polygon extrudes the other way. Added
  to a part it shows up as a second floating solid (check warns "2 separate solids"); **used as a
  cutter it silently removes nothing**, so confirm every cut with a section render or `require.hole` /
  `keep_out`. Build one side and `mirror(s, about=Plane.YZ)`, or `extrude(..., both=True)`.
- `extrude(Plane.XZ * sketch, d/2, both=True)` gives a part centred on y=0. Avoid guessing extrude signs.
- When unsure about a direction or position, check it: `agentcad inspect` gives exact holes and the bounding box.

## 3D printing rules of thumb

- Orientation: biggest flat face on the bed; set `print_rot` for parts printed flipped.
- Overhangs ≤ 45° from vertical. Chamfer (45°) the bottom edges instead of filleting them.
- Holes horizontal *in print orientation*: `teardrop_hole(..., point=ac.print_up(rot))`. Vertical holes need nothing.
- Walls ≥ 2 nozzle widths (0.8 mm); structural walls 1.6–3 mm. Screw bosses: use `insert_boss_d`.
- Fits are per side: slip 0.2 mm, press 0.05–0.1 mm. Use `ac.fit()` and test with `require.clearance`.
- Threads: heat-set inserts beat printed threads below M8; self-tapping into `tap_hole` is fine for
  light loads. M8 and up print well with `lib.thread`, axis vertical.
- Strength: layers are the weak direction. If `require.bending` says "across layers", printing the
  part on its side often doubles the margin. Material numbers (`agentcad info materials`: tensile,
  layer_factor, max_strain) are rough; keep a safety factor of 2 or more.
- Moving parts: test the whole motion with `swing` / `slide`, not just the rest position.
- Bridges up to ~10 mm print fine; longer flat ceilings need support or a redesign.
- Flat ledges held on one side (groove ceilings, lips) fail above 1 mm: chamfer their underside to 45°.
- Bed too small? The bed check says whether turning the part about z makes it fit.

## Reporting back

State: what the part does, key dimensions, which checks pass (and any warnings), print
orientation and material, the render path you looked at, and the exported files.
