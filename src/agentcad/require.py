"""Requirements: checks a model must pass. Write these before modelling.

Every function registers a check on the current model and returns nothing.
``agentcad check`` runs them and reports pass/fail with measured values.

Example::

    require.min_wall("case")
    require.clearance("lid", "case", 0.2, tol=0.05)
    require.hole("case", 3.4, at=(10, 10), axis="z")
"""

from __future__ import annotations

import itertools
from typing import Callable, Iterable

import numpy as np

from . import analysis as A
from .registry import Model, Requirement, caller_source, current

AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def _axis(a) -> tuple[float, float, float] | None:
    if a is None:
        return None
    if isinstance(a, str):
        return AXES[a.lower().lstrip("+-")]
    v = np.array(a, dtype=float)
    return tuple(v / np.linalg.norm(v))


def _ok(measured, expected, msg: str = "", **extra) -> dict:
    return {"status": "pass", "measured": measured, "expected": expected, "message": msg, **extra}


def _fail(measured, expected, msg: str, **extra) -> dict:
    return {"status": "fail", "measured": measured, "expected": expected, "message": msg, **extra}


def _warn(measured, expected, msg: str, **extra) -> dict:
    return {"status": "warn", "measured": measured, "expected": expected, "message": msg, **extra}


def _register(kind: str, label: str, fn: Callable[[Model], dict]) -> None:
    current().requirements.append(Requirement(kind, label, fn, caller_source()))


def _mesh(m: Model, part: str):
    """Mesh of the part in its print orientation (for print checks)."""
    return m.cached(("print_mesh", part), lambda: A.to_mesh(m.get_part(part).print_shape))


def _printed(m: Model) -> list[str]:
    return [n for n, p in m.parts.items() if p.printed]


# ------------------------------------------------------------------ print checks

def min_wall(part: str, mm: float | None = None) -> None:
    """Thinnest wall of ``part`` must be at least ``mm`` (default: printer profile min wall)."""

    def run(m: Model) -> dict:
        limit = mm if mm is not None else m.profile.min_wall
        w = A.wall_thickness(_mesh(m, part), threshold=limit)
        rec = m.get_part(part)
        w.at = rec.to_model(w.at)
        for t in w.thin_spots:
            t["at"] = rec.to_model(t["at"])
        measured = A.rnd(w.min, 3)
        if w.min + 1e-6 >= limit:
            return _ok(measured, f">= {limit}", at=w.at)
        return _fail(measured, f">= {limit}", f"wall is {measured} mm at {w.at} (model coords); thicken it, or look for a sliver or "
                     f"undercut there with `render --section`",
                     at=w.at, thin_spots=w.thin_spots)

    _register("min_wall", f"{part}: min wall", run)


def max_overhang(part: str, deg: float | None = None, max_bridge: float = 10.0, ledge: float = 1.0) -> None:
    """No downward faces steeper than ``deg`` from vertical (default: material limit), unless held up.

    A region held by walls on two opposite sides passes as a bridge if its span <= ``max_bridge`` mm
    (flat ceilings, round pins between knuckles). A region sticking out <= ``ledge`` mm from its wall
    passes too (thread flanks, short lips). Use lib.teardrop_hole for horizontal holes.
    """

    hints = {
        "unsupported": "nothing holds it up: use a teardrop for horizontal holes, a 45 deg chamfer under it, "
                       "or rotate the part",
        "long_bridge": "bridge too long: add a pillar or rib under it, or rotate the part",
        "ledge": "flat ledge held on one side only: chamfer its underside to <= 45 deg, or rotate the part",
        "overhang": "slope too steep: chamfer to <= 45 deg, or rotate the part so this face points up",
    }

    def run(m: Model) -> dict:
        limit = deg if deg is not None else m.profile.mat.max_overhang
        o = A.overhangs(_mesh(m, part), limit, max_bridge, ledge=ledge)
        rec = m.get_part(part)
        for r in o["regions"]:
            r["center"] = rec.to_model(r["center"])  # report in model coordinates; z/angles stay in print pose
        bad = o["problem_regions"]
        bridges = [r for r in o["regions"] if r["kind"] == "bridge"]
        if not bad:
            return _ok(0, f"<= {limit} deg", bridges=bridges[:5])
        worst = bad[0]
        size = (f"span {worst['span_mm']} mm" if worst["span_mm"] is not None else
                f"sticks out {worst['reach_mm']} mm" if worst["reach_mm"] is not None else "no support")
        return _fail(len(bad), f"0 regions over {limit} deg",
                     f"{len(bad)} region(s) need support; largest: {worst['area_mm2']} mm2 {worst['kind']} "
                     f"({size}, {worst['max_angle_deg']} deg) at {worst['center']}. {hints[worst['kind']]}",
                     regions=bad[:8], bridges=bridges[:5])

    _register("max_overhang", f"{part}: overhangs", run)


def fits_bed(part: str | None = None) -> None:
    """Part (default: every printed part or group) fits the printer's build volume in its print pose."""

    def run(m: Model) -> dict:
        return _bed_check(m, [_unit_of(m, part)] if part else m.print_units())

    _register("fits_bed", f"{part or 'all parts'}: fits bed", run)


def _unit_of(m: Model, name: str) -> list[str]:
    p = m.get_part(name)
    return [r.name for r in p.members] if p.group else [name]


def _unit_points(m: Model, unit: list[str]) -> np.ndarray:
    return np.vstack([_mesh(m, n).vertices for n in unit])


def _bed_check(m: Model, units: list[list[str]]) -> dict:
    bed = list(m.profile.bed)
    too_big, msgs = {}, []
    for u in units:
        if not any(m.get_part(n).shape.solids() for n in u):
            continue  # empty part: the valid-solid check already reports it
        pts = _unit_points(m, u)
        size = pts.max(axis=0) - pts.min(axis=0)
        if all(a <= b + 1e-6 for a, b in zip(size, bed)):
            continue
        label = m.get_part(u[0]).group if len(u) > 1 else u[0]
        too_big[label] = A.rnd(size, 2)
        over = ", ".join(f"{a - b:.1f} mm too {w} in {ax}" for a, b, ax, w in
                         zip(size, bed, "xyz", ("wide", "deep", "tall")) if a > b + 1e-6)
        msg = f"{label} is {' x '.join(f'{v:.1f}' for v in size)} mm on a {' x '.join(map(str, bed))} bed ({over})"
        if size[2] <= bed[2] + 1e-6:
            ang = _fitting_spin(pts[:, :2], bed[0], bed[1])
            msg += (f"; it fits if you turn it {ang} deg about z (add {ang} to print_rot z)" if ang is not None
                    else "; no turn about z makes it fit: split it, or lay it on another face")
        else:
            msg += "; lay it on another face with print_rot, or split it"
        msgs.append(msg)
    n = len(units)
    if not too_big:
        return _ok(n, f"within {bed}")
    return _fail(too_big, f"within {bed}", f"too big for {m.profile.printer}: " + "; ".join(msgs))


def _fitting_spin(xy: np.ndarray, bx: float, by: float) -> int | None:
    """Smallest whole-degree turn about z that makes the footprint fit the bed, or None."""
    try:
        from scipy.spatial import ConvexHull

        xy = xy[ConvexHull(xy).vertices]
    except Exception:  # noqa: BLE001 - degenerate footprint, use all points
        pass
    for ang in range(0, 180):
        t = np.radians(ang)
        r = xy @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
        w, h = r.max(axis=0) - r.min(axis=0)
        if w <= bx + 1e-6 and h <= by + 1e-6:
            return ang
    return None


def min_bed_contact(part: str, mm2: float) -> None:
    """Flat area touching the bed is at least ``mm2`` (adhesion/stability)."""

    def run(m: Model) -> dict:
        area = A.first_layer_area(m.get_part(part).print_shape)
        if area >= mm2:
            return _ok(A.rnd(area, 1), f">= {mm2}")
        return _fail(A.rnd(area, 1), f">= {mm2}",
                     "too little flat area on the bed; add a flat base, a brim feature, or re-orient")

    _register("min_bed_contact", f"{part}: bed contact", run)


def max_mass(part: str, grams: float) -> None:
    def run(m: Model) -> dict:
        g = m.get_part(part).shape.volume / 1000 * m.profile.mat.density
        return (_ok if g <= grams else _fail)(A.rnd(g, 2), f"<= {grams} g",
                                              "" if g <= grams else "too heavy; hollow it out or thin walls")

    _register("max_mass", f"{part}: mass", run)


# ------------------------------------------------------------------ dimensions

def size(part: str, x: float | None = None, y: float | None = None, z: float | None = None,
         *, tol: float = 0.05, max: Iterable[float | None] | None = None,
         min: Iterable[float | None] | None = None) -> None:
    """Bounding-box size. ``x/y/z`` are exact (± tol); ``max``/``min`` are limits per axis."""

    def run(m: Model) -> dict:
        s = m.get_part(part).shape.bounding_box().size
        got = [s.X, s.Y, s.Z]
        problems = []
        for i, want in enumerate((x, y, z)):
            if want is not None and abs(got[i] - want) > tol:
                problems.append(f"{'xyz'[i]} is {got[i]:.3f}, want {want} ± {tol}")
        for lim, op, word in ((max, lambda a, b: a > b + 1e-6, "over"), (min, lambda a, b: a < b - 1e-6, "under")):
            if lim is not None:
                for i, v in enumerate(lim):
                    if v is not None and op(got[i], v):
                        problems.append(f"{'xyz'[i]} is {got[i]:.3f}, {word} limit {v}")
        exp = {"exact": [x, y, z], "tol": tol, "max": list(max) if max else None, "min": list(min) if min else None}
        if not problems:
            return _ok(A.rnd(got, 3), exp)
        return _fail(A.rnd(got, 3), exp, "; ".join(problems))

    _register("size", f"{part}: size", run)


def hole(part: str, diameter: float, *, at: Iterable[float] | None = None, axis=None,
         tol: float = 0.05, count: int | None = None, pos_tol: float = 0.05) -> None:
    """The real geometry has a hole of ``diameter`` (± tol).

    ``at``: (x, y) for a z-axis hole, or (x, y, z) any point on the hole axis.
    ``count``: exact number of such holes when ``at`` is not given.
    """

    want_axis = _axis(axis)

    def run(m: Model) -> dict:
        hs = m.cached(("holes", part), lambda: A.holes(m.get_part(part).shape))
        cands = [h for h in hs if abs(h["diameter"] - diameter) <= tol]
        if want_axis is not None:
            cands = [h for h in cands if abs(abs(float(np.dot(h["axis"], want_axis))) - 1) < 1e-3]
        if at is not None:
            p = list(at)
            matched = []
            for h in cands:
                c, d = np.array(h["center"]), np.array(h["axis"])
                if len(p) == 2:
                    # compare in the plane perpendicular to the axis, using the two other coords
                    k = int(np.argmax(np.abs(d)))
                    other = [i for i in range(3) if i != k]
                    off = np.array([c[other[0]] - p[0], c[other[1]] - p[1]])
                    dist = float(np.linalg.norm(off))
                else:
                    off = np.array(p) - c
                    dist = float(np.linalg.norm(off - np.dot(off, d) * d))
                matched.append((dist, h))
            matched.sort(key=lambda t: t[0])
            if matched and matched[0][0] <= pos_tol:
                return _ok(matched[0][1], {"diameter": diameter, "at": p})
            near = [h for h in hs if abs(h["diameter"] - diameter) <= 1.0][:6]
            hint = _comp_hint(m, diameter, hs)
            if matched:
                d0, h0 = matched[0]
                return _fail(h0, {"diameter": diameter, "at": p},
                             f"closest {diameter} mm hole is {d0:.3f} mm off target (center {h0['center']}){hint}")
            return _fail(near, {"diameter": diameter, "at": p},
                         f"no {diameter} ± {tol} mm hole found; nearby sizes: {[h['diameter'] for h in near]}{hint}")
        n = len(cands)
        hint = _comp_hint(m, diameter, hs)
        if count is None:
            return (_ok if n else _fail)(n, ">= 1", "" if n else f"no {diameter} ± {tol} mm hole found{hint}",
                                         holes=cands[:10])
        return (_ok if n == count else _fail)(n, count, "" if n == count else f"found {n} holes of {diameter} mm{hint}",
                                              holes=cands[:10])

    _register("hole", f"{part}: hole d{diameter}" + (f" at {tuple(at)}" if at is not None else ""), run)


def _comp_hint(m: Model, diameter: float, hs: list[dict]) -> str:
    """Spot the common mistake of passing an already-compensated size to a lib cutter."""
    c = m.profile.hole_comp
    if c and any(abs(h["diameter"] - (diameter + c)) <= 0.01 for h in hs):
        return (f". There is a d{diameter + c:.4g} hole: lib cutters add hole_comp ({c}) themselves, so pass "
                f"them the nominal size ({diameter - c:.4g}), not the cut size")
    return ""


def distance(a: str, b: str, mm: float, *, tol: float = 0.05) -> None:
    """Distance between two features (``part.feature``). Parallel axes: axis-to-axis distance."""

    def run(m: Model) -> dict:
        d = A.feature_distance(m.get_feature(a), m.get_feature(b))
        if abs(d - mm) <= tol:
            return _ok(A.rnd(d), f"{mm} ± {tol}")
        return _fail(A.rnd(d), f"{mm} ± {tol}", f"{a} to {b} is {d:.4f} mm, off by {d - mm:+.4f}")

    _register("distance", f"{a} ↔ {b}", run)


def keep_out(part: str, region, label: str | None = None) -> None:
    """No material of ``part`` inside ``region=((x0, y0, z0), (x1, y1, z1))``: cavities, cable paths,
    space for a PCB or a screwdriver. Use None for "unbounded" in a coordinate."""

    def run(m: Model) -> dict:
        s = m.get_part(part).shape
        clipped = _clip(s, region)
        v = clipped.volume if clipped is not None else 0.0
        exp = {"region": [list(region[0]), list(region[1])], "volume": 0}
        if v <= 1e-4:
            return _ok(0.0, exp)
        bb = clipped.bounding_box()
        return _fail(A.rnd(v, 3), exp, f"{v:.3f} mm3 of {part} inside the keep-out region, between "
                                       f"{A.rnd([bb.min.X, bb.min.Y, bb.min.Z], 2)} and "
                                       f"{A.rnd([bb.max.X, bb.max.Y, bb.max.Z], 2)}",
                     at=A.rnd([(bb.min.X + bb.max.X) / 2, (bb.min.Y + bb.max.Y) / 2, (bb.min.Z + bb.max.Z) / 2], 2))

    _register("keep_out", label or f"{part}: keep-out region", run)


# ------------------------------------------------------------------ assemblies

def no_overlap(*parts: str) -> None:
    """Parts do not intersect. No args = every pair of parts."""

    def run(m: Model) -> dict:
        names = list(parts) or list(m.parts)
        hits = []
        for a, b in itertools.combinations(names, 2):
            v = A.overlap_volume(m.get_part(a).shape, m.get_part(b).shape)
            if v > 1e-6:
                hits.append({"parts": [a, b], "overlap_mm3": A.rnd(v, 4)})
        if not hits:
            return _ok(0, "0 overlaps")
        return _fail(hits, "0 overlaps", "parts intersect: " + ", ".join(f"{h['parts'][0]}/{h['parts'][1]} "
                                                                       f"{h['overlap_mm3']} mm3" for h in hits))

    _register("no_overlap", "no overlap: " + (", ".join(parts) or "all parts"), run)


def clearance(a: str, b: str, mm: float | None = None, *, tol: float = 0.05,
              min: float | None = None, max: float | None = None, within=None) -> None:
    """Smallest gap between parts ``a`` and ``b``. Only the single closest spot counts: to check that
    every facing surface keeps a fit (a lid that must not rattle), use ``require.gap``.

    ``mm`` ± ``tol`` for an exact gap, or ``min``/``max`` bounds. Use ``agentcad.fit("slip")``
    for printer-appropriate values.
    ``within=((x0, y0, z0), (x1, y1, z1))`` only measures inside that box, e.g. just the lip of a lid
    that otherwise rests on the box. Use None in a coordinate for "unbounded".
    """

    lo = min if min is not None else (mm - tol if mm is not None else None)
    hi = max if max is not None else (mm + tol if mm is not None else None)

    def run(m: Model) -> dict:
        sa, sb = m.get_part(a).shape, m.get_part(b).shape
        if within is not None:
            sa, sb = _clip(sa, within), _clip(sb, within)
            if sa is None or sb is None:
                return _fail(None, {"min": lo, "max": hi}, f"'within' box does not contain both {a} and {b}")
        d, pa, pb = A.min_distance(sa, sb)
        exp = {"min": lo, "max": hi}
        if d < 1e-9:
            v = A.overlap_volume(sa, sb)
            if v <= 1e-6 and lo is not None and lo <= 0:
                return _ok(0.0, exp, at=pa)  # touching is inside a range that starts at 0
            what = f"overlap by {v:.4f} mm3" if v > 1e-6 else "touch (zero gap)"
            hint = ("" if v > 1e-6 else "; if one rests on the other, use require.contact for that and "
                    "require.gap(..., within=...) for the faces that must keep a gap")
            return _fail(0.0, exp, f"{a} and {b} {what} near {pa}{hint}", at=pa)
        problems = []
        if lo is not None and d < lo - 1e-9:
            problems.append(f"gap {d:.4f} < {lo}")
        if hi is not None and d > hi + 1e-9:
            problems.append(f"gap {d:.4f} > {hi}")
        if problems:
            return _fail(A.rnd(d), exp, f"{'; '.join(problems)} (closest points {pa} / {pb})", at=pa)
        return _ok(A.rnd(d), exp, at=pa)

    _register("clearance", f"{a} ↔ {b}: clearance", run)


def contact(a: str, b: str, *, within=None) -> None:
    """``a`` touches ``b`` (zero gap) without overlapping: a part resting on another, a phone on a stand."""

    def run(m: Model) -> dict:
        sa, sb = m.get_part(a).shape, m.get_part(b).shape
        if within is not None:
            sa, sb = _clip(sa, within), _clip(sb, within)
            if sa is None or sb is None:
                return _fail(None, 0, f"'within' box does not contain both {a} and {b}")
        d, pa, pb = A.min_distance(sa, sb)
        v = A.overlap_volume(sa, sb) if d < 1e-6 else 0.0
        if v > 1e-6:
            return _fail(0.0, "touching, no overlap", f"{a} and {b} overlap by {v:.4f} mm3 near {pa}", at=pa)
        if d > 1e-3:
            return _fail(A.rnd(d), 0, f"{a} does not touch {b}: {d:.4f} mm apart (closest points {pa} / {pb})",
                         at=pa)
        return _ok(0.0, 0, at=pa)

    _register("contact", f"{a} rests on {b}", run)


def gap(a: str, b: str, min: float, max: float, *, within=None, reach: float | None = None) -> None:
    """Every surface of ``a`` that faces ``b`` keeps a gap between ``min`` and ``max``.

    Unlike ``clearance`` (one closest spot), this measures the gap all over the facing surfaces, so a lid
    that is tight on one side but rattles on another fails. Use for slip/press fits, sliders, pins in
    holes. Surfaces farther apart than ``reach`` (default ``max`` + 1 mm) do not face each other and are
    ignored. ``within=((x0,y0,z0),(x1,y1,z1))`` limits where it measures.
    """
    reach_ = reach if reach is not None else max + 1.0

    def run(m: Model) -> dict:
        ma = m.cached(("model_mesh", a), lambda: A.to_mesh(m.get_part(a).shape))
        mb = m.cached(("model_mesh", b), lambda: A.to_mesh(m.get_part(b).shape))
        g = A.facing_gaps(ma, mb, reach_, within=within)
        exp = {"min": min, "max": max}
        if g is None:
            return _fail(None, exp, f"no surface of {a} faces {b} within {reach_} mm"
                         + (" inside the 'within' box" if within is not None else ""))
        msgs = []
        if g["min"] < min - 1e-3:
            msgs.append(f"tight: {g['min']:.3f} mm at {g['min_at']}")
        if g["max"] > max + 1e-3:
            msgs.append(f"loose: {g['max']:.3f} mm at {g['max_at']}")
        measured = [A.rnd(g["min"], 3), A.rnd(g["max"], 3)]
        if msgs:
            return _fail(measured, exp, f"gap between {a} and {b} runs {measured[0]}..{measured[1]} mm; "
                         + "; ".join(msgs), at=g["max_at"] if g["max"] > max + 1e-3 else g["min_at"])
        return _ok(measured, exp)

    _register("gap", f"{a} ↔ {b}: gap", run)


def _clip(shape, within):
    from build123d import Box, Pos

    (x0, y0, z0), (x1, y1, z1) = within
    bb = shape.bounding_box()
    x0 = bb.min.X - 1 if x0 is None else x0
    y0 = bb.min.Y - 1 if y0 is None else y0
    z0 = bb.min.Z - 1 if z0 is None else z0
    x1 = bb.max.X + 1 if x1 is None else x1
    y1 = bb.max.Y + 1 if y1 is None else y1
    z1 = bb.max.Z + 1 if z1 is None else z1
    region = Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)
    out = shape & region
    return out if out is not None and out.volume > 1e-9 else None


# ------------------------------------------------------------------ escape hatch

def that(label: str, fn: Callable[[Model], object]) -> None:
    """Custom check. ``fn(model)`` returns bool, or (bool, measured), or a result dict.

    ``model.parts["name"].shape`` is the build123d shape.
    """

    def run(m: Model) -> dict:
        r = fn(m)
        if isinstance(r, dict):
            return r
        if isinstance(r, tuple):
            ok, measured = r
        else:
            ok, measured = bool(r), bool(r)
        return (_ok if ok else _fail)(measured, True, "" if ok else "custom check returned False")

    _register("custom", label, run)


# ------------------------------------------------------------------ automatic checks

def automatic(m: Model) -> list[Requirement]:
    """Checks every model gets: valid solids, bed fit, declared hole features exist."""
    from .registry import Source

    reqs: list[Requirement] = []
    for name, p in m.parts.items():
        def valid(mm: Model, name=name) -> dict:
            s = mm.get_part(name).shape
            n = len(s.solids())
            if not s.is_valid:
                return _fail(False, True, "shape is not a valid solid (bad boolean or self-intersection)")
            if n == 0:
                if not s.faces():
                    return _fail(0, 1, "empty shape: a cut removed everything (is the cutter bigger than the "
                                       "part?) or an intersection had no overlap")
                return _fail(0, 1, "no solid: this is a face/sketch, extrude it")
            if n > 1:
                return _warn(n, 1, f"{n} separate solids in one part. If they are meant to be one piece, fuse "
                                   "them (they only touch, or a gap split them). If they move against each other "
                                   "(print-in-place), register each as its own part with the same group=")
            return _ok(n, 1)
        reqs.append(Requirement("valid", f"{name}: valid solid", valid, p.source, "auto"))

    if m.print_units():
        reqs.append(Requirement("fits_bed", "all printed parts fit the bed",
                                lambda mm: _bed_check(mm, mm.print_units()), Source("<auto>", 0), "auto"))
    if len(m.print_units()) > 1:
        def plate(mm: Model) -> dict:
            from .inspection import plate_layout

            lay = plate_layout(mm)
            bed = list(mm.profile.bed[:2])
            size = A.rnd(lay["size"], 1)
            if lay["fits"]:
                return _ok(size, f"within {bed}")
            return _warn(size, f"within {bed}", f"{len(mm.print_units())} objects need {size[0]} x {size[1]} mm "
                         f"laid out, more than the {bed[0]} x {bed[1]} bed: `export` writes one combined 3MF only if "
                         "it fits; use `export --separate` and print them in turns")
        reqs.append(Requirement("plate", "all printed parts fit on one plate", plate, Source("<auto>", 0), "auto"))

    for ref, f in m.features.items():
        if f.diameter is None or f.axis is None:
            continue

        def feat(mm: Model, f=f) -> dict:
            hs = mm.cached(("holes", f.part), lambda: A.holes(mm.get_part(f.part).shape))
            ax = np.array(f.axis) / np.linalg.norm(f.axis)
            p = np.array(f.at)
            best = None
            for h in hs:
                if abs(abs(float(np.dot(h["axis"], ax))) - 1) > 1e-3:
                    continue
                off = p - np.array(h["center"])
                dist = float(np.linalg.norm(off - np.dot(off, ax) * ax))
                score = dist + abs(h["diameter"] - f.diameter)
                if best is None or score < best[0]:
                    best = (score, dist, h)
            if best and best[1] <= 0.05 and abs(best[2]["diameter"] - f.diameter) <= 0.05:
                return _ok(best[2], f.to_dict())
            if best:
                return _fail(best[2], f.to_dict(),
                             f"declared feature {f.ref} does not match the geometry: nearest hole is "
                             f"d{best[2]['diameter']} at {best[2]['center']} ({best[1]:.3f} mm off axis)")
            return _fail(None, f.to_dict(), f"declared feature {f.ref} has no matching hole in the geometry")
        reqs.append(Requirement("feature", f"feature {ref} exists in geometry", feat, f.source, "auto"))
    return reqs
