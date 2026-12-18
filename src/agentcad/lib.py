"""Hardware library for 3D printed parts: screws, nuts, inserts, bearings, magnets.

Dimensions are standard nominal values (ISO 273/4762/10642/4032, common heat-set
insert vendors). Always check against the datasheet of the hardware you buy.

Cutter convention: every ``*_hole`` / ``*_pocket`` / ``*_trap`` function returns a
build123d solid meant to be SUBTRACTED. It starts at z=0 and goes DOWN into -z,
centred on the z axis. Place it on the surface you want to cut::

    plate -= Pos(10, 10, plate_top) * lib.clearance_hole("M3", depth=6)

Rotate it for other directions, e.g. ``Rot(0, 90, 0)``.
Hole diameters include the printer profile's ``hole_comp`` (printed holes shrink).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from build123d import Align, Cone, Cylinder, Part, Pos, Rot, extrude, RegularPolygon, Plane, Polygon

from .registry import current


# --------------------------------------------------------------------------- data

@dataclass(frozen=True)
class Screw:
    size: str
    d: float  # nominal major diameter
    pitch: float
    clearance: dict  # ISO 273: close / normal / loose
    tap: float  # hole for self-tapping into plastic
    shcs_head_d: float  # socket head cap screw ISO 4762
    shcs_head_h: float
    csk_head_d: float  # countersunk ISO 10642
    nut_af: float  # hex nut across flats ISO 4032
    nut_h: float


SCREWS: dict[str, Screw] = {s.size: s for s in [
    Screw("M2", 2.0, 0.40, {"close": 2.2, "normal": 2.4, "loose": 2.6}, 1.7, 3.8, 2.0, 4.0, 4.0, 1.6),
    Screw("M2.5", 2.5, 0.45, {"close": 2.7, "normal": 2.9, "loose": 3.1}, 2.1, 4.5, 2.5, 5.0, 5.0, 2.0),
    Screw("M3", 3.0, 0.50, {"close": 3.2, "normal": 3.4, "loose": 3.6}, 2.6, 5.5, 3.0, 6.0, 5.5, 2.4),
    Screw("M4", 4.0, 0.70, {"close": 4.3, "normal": 4.5, "loose": 4.8}, 3.5, 7.0, 4.0, 8.0, 7.0, 3.2),
    Screw("M5", 5.0, 0.80, {"close": 5.3, "normal": 5.5, "loose": 5.8}, 4.4, 8.5, 5.0, 10.0, 8.0, 4.7),
    Screw("M6", 6.0, 1.00, {"close": 6.4, "normal": 6.6, "loose": 7.0}, 5.3, 10.0, 6.0, 12.0, 10.0, 5.2),
]}


@dataclass(frozen=True)
class Insert:
    size: str
    hole_d: float  # recommended printed hole diameter
    length: float  # insert length; hole depth should exceed this
    outer_d: float  # knurl OD, for min wall around it


# Typical brass heat-set inserts (CNC Kitchen / Ruthex style, standard length).
INSERTS: dict[str, Insert] = {i.size: i for i in [
    Insert("M2", 3.2, 4.0, 3.6),
    Insert("M2.5", 3.5, 4.0, 4.0),
    Insert("M3", 4.0, 5.7, 4.6),
    Insert("M4", 5.6, 8.1, 6.3),
    Insert("M5", 6.4, 9.5, 7.1),
    Insert("M6", 8.0, 12.7, 8.7),
]}


@dataclass(frozen=True)
class Bearing:
    name: str
    bore: float
    od: float
    width: float


BEARINGS: dict[str, Bearing] = {b.name: b for b in [
    Bearing("MR63", 3, 6, 2.5), Bearing("MR85", 5, 8, 2.5), Bearing("MR105", 5, 10, 4),
    Bearing("623", 3, 10, 4), Bearing("624", 4, 13, 5), Bearing("625", 5, 16, 5),
    Bearing("626", 6, 19, 6), Bearing("608", 8, 22, 7), Bearing("688", 8, 16, 5),
    Bearing("6000", 10, 26, 8), Bearing("6001", 12, 28, 8), Bearing("6200", 10, 30, 9),
    Bearing("6201", 12, 32, 10), Bearing("6202", 15, 35, 11), Bearing("6800", 10, 19, 5),
    Bearing("LM8UU", 8, 15, 24), Bearing("LM10UU", 10, 19, 29),
]}


def screw(size: str) -> Screw:
    if size not in SCREWS:
        raise ValueError(f"unknown screw {size!r}; known: {', '.join(SCREWS)}")
    return SCREWS[size]


def insert(size: str) -> Insert:
    if size not in INSERTS:
        raise ValueError(f"unknown insert {size!r}; known: {', '.join(INSERTS)}")
    return INSERTS[size]


def bearing(name: str) -> Bearing:
    if name not in BEARINGS:
        raise ValueError(f"unknown bearing {name!r}; known: {', '.join(BEARINGS)}")
    return BEARINGS[name]


def _comp() -> float:
    return current().profile.hole_comp


def _down_cyl(d: float, depth: float) -> Part:
    return Cylinder(d / 2, depth, align=(Align.CENTER, Align.CENTER, Align.MAX))


# --------------------------------------------------------------------------- cutters

def hole(d: float, depth: float, *, comp: float | None = None) -> Part:
    """Plain round hole of nominal diameter ``d`` (plus printer hole compensation)."""
    return _down_cyl(d + (_comp() if comp is None else comp), depth)


def clearance_hole(size: str, depth: float, *, fit: str = "normal", head: str | None = None,
                   head_depth: float | None = None, comp: float | None = None) -> Part:
    """Through/clearance hole for a screw. ``head``: None, "socket" (counterbore) or "countersunk"."""
    s = screw(size)
    c = _comp() if comp is None else comp
    d = s.clearance[fit] + c
    cut = _down_cyl(d, depth)
    if head == "socket":
        hd = head_depth if head_depth is not None else s.shcs_head_h + 0.2
        cut += _down_cyl(s.shcs_head_d + 0.4 + c, hd)
    elif head == "countersunk":
        hd_d = s.csk_head_d + 0.2 + c
        h = (hd_d - d) / 2  # 90 degree countersink
        # widest at the surface (z=0), narrowing to the shank diameter at z=-h
        cut += Cone(d / 2, hd_d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MAX))
    elif head is not None:
        raise ValueError("head must be None, 'socket' or 'countersunk'")
    return cut


def tap_hole(size: str, depth: float, *, comp: float | None = None) -> Part:
    """Pilot hole for a metric screw threading directly into plastic."""
    return _down_cyl(screw(size).tap + (_comp() if comp is None else comp), depth)


def insert_hole(size: str, depth: float | None = None, *, extra: float = 1.0) -> Part:
    """Hole for a heat-set insert. Depth defaults to insert length + ``extra`` mm for melt overflow.

    No hole compensation: the vendor diameter is already sized for printing.
    """
    i = insert(size)
    return _down_cyl(i.hole_d, depth if depth is not None else i.length + extra)


def insert_boss_d(size: str, wall: float | None = None) -> float:
    """Outer diameter for a boss around a heat-set insert (default wall: 2 x profile min wall)."""
    i = insert(size)
    w = wall if wall is not None else max(1.6, 2 * current().profile.min_wall)
    return round(i.outer_d + 2 * w, 2)


def nut_trap(size: str, depth: float | None = None, *, fit: str = "snug", screw_depth: float = 0.0) -> Part:
    """Hex pocket for a nut, flats aligned to the x axis. Optional screw clearance below it."""
    s = screw(size)
    af = s.nut_af + 2 * current().profile.fit(fit)
    d_corners = af / math.cos(math.pi / 6)
    h = depth if depth is not None else s.nut_h + 0.3
    hexagon = Plane.XY * RegularPolygon(d_corners / 2, 6, major_radius=True)
    cut = Pos(0, 0, -h) * extrude(hexagon, h)
    if screw_depth > 0:
        cut += Pos(0, 0, -h) * clearance_hole(size, screw_depth)
    return cut


def bearing_pocket(name: str, *, fit: str = "press", depth: float | None = None,
                   shaft_clearance: float = 1.0, through: float = 0.0) -> Part:
    """Pocket for a bearing's outer race (diameter = OD + 2*fit), plus an optional through hole
    ``through`` mm deep below it, sized bore + 2*shaft_clearance so the shaft does not rub."""
    b = bearing(name)
    gap = current().profile.fit(fit)
    cut = _down_cyl(b.od + 2 * gap, depth if depth is not None else b.width)
    if through > 0:
        cut += Pos(0, 0, -(depth if depth is not None else b.width)) * _down_cyl(b.bore + 2 * shaft_clearance, through)
    return cut


def magnet_pocket(d: float, h: float, *, fit: str = "snug") -> Part:
    """Pocket for a round magnet (``d`` x ``h`` mm)."""
    gap = current().profile.fit(fit)
    return _down_cyl(d + 2 * gap, h + 0.1)


def teardrop_hole(d: float, length: float, *, axis="y", point="z", comp: float | None = None,
                  angle: float = 45) -> Part:
    """Horizontal hole that prints without support: round hole with a 45 degree roof.

    Starts at the origin and runs ``length`` along ``axis`` ("x", "-y", or a vector). The tip faces
    ``point``, which must be the direction that is UP WHILE PRINTING, in model coordinates. For a part
    with ``print_rot``, use ``point=ac.print_up((rx, ry, rz))``.
    """
    dd = d + (_comp() if comp is None else comp)
    r = dd / 2
    a = math.radians(angle)
    tip = r / math.sin(a)
    tx, tz = r * math.cos(a), r * math.sin(a)
    tri = Polygon((-tx, tz), (0, tip), (tx, tz), align=None)
    prof = Plane.XZ * tri
    body = Rot(-90, 0, 0) * Cylinder(r, length, align=(Align.CENTER, Align.CENTER, Align.MIN))
    roof = extrude(prof, amount=length, dir=(0, 1, 0))
    base = body + roof  # axis +y, tip +z
    return _orient(base, axis, point)


def _vec(v) -> tuple[float, float, float]:
    if isinstance(v, str):
        sign = -1.0 if v.startswith("-") else 1.0
        k = v.lstrip("+-").lower()
        return tuple(sign * c for c in {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[k])
    n = math.sqrt(sum(c * c for c in v))
    return tuple(float(c) / n for c in v)


def _orient(shape, axis, point):
    """Map a shape built with axis +y and tip +z onto the given axis and tip directions."""
    ay, pz = _vec(axis), _vec(point)
    if abs(sum(i * j for i, j in zip(ay, pz))) > 1e-6:
        raise ValueError(f"teardrop point {point} must be perpendicular to the hole axis {axis}; "
                         "a vertical hole does not need a teardrop")
    if ay == (0.0, 1.0, 0.0) and pz == (0.0, 0.0, 1.0):
        return shape
    x = (ay[1] * pz[2] - ay[2] * pz[1], ay[2] * pz[0] - ay[0] * pz[2], ay[0] * pz[1] - ay[1] * pz[0])
    return Plane(origin=(0, 0, 0), x_dir=x, z_dir=pz).location * shape


def clearance_d(size: str, fit: str = "normal") -> float:
    """Diameter that ``clearance_hole(size)`` actually cuts (nominal clearance + hole_comp).
    Use it in ``require.hole`` and ``ac.feature`` so the numbers match the geometry."""
    return round(screw(size).clearance[fit] + _comp(), 4)


def hole_d(d: float) -> float:
    """Diameter ``hole(d)`` / ``teardrop_hole(d)`` actually cut (d + hole_comp)."""
    return round(d + _comp(), 4)


def fit(kind: str) -> float:
    """Per-side clearance (mm) for the active printer/material: press, snug, slip, loose."""
    return current().profile.fit(kind)


# --------------------------------------------------------------------------- snap fits

def snap_hook(length: float, thickness: float, width: float, undercut: float, *,
              lead_angle: float = 30.0, land: float = 0.4) -> Part:
    """Cantilever snap hook to ADD to a part (not a cutter).

    The beam stands on z=0 and runs up +z for ``length``; it is ``thickness`` thick in x (x = 0..t) and
    ``width`` wide, centred on y. At the tip a catch sticks out +x by ``undercut`` (how far the beam must
    bend to pass): a flat retaining face underneath and a lead-in slope ``lead_angle`` deg from
    vertical on top. Rotate/place it with ``Pos``/``Rot``.

    Check the bend with ``snap_strain(length, thickness, undercut)`` <= ``ac.profile().mat.max_strain``.
    Print it with the beam lying along the bed (layers along the beam), or it snaps off at the root.
    The catch's flat underside is a ledge ``undercut`` mm wide: keep undercut <= 1 mm or it needs the
    beam printed on its side.
    """
    from build123d import Box

    lead_h = undercut / math.tan(math.radians(lead_angle))
    z_catch = length - lead_h - land
    if z_catch <= 0:
        raise ValueError(f"snap_hook: catch ({lead_h + land:.2f} mm tall) does not fit on a {length} mm beam")
    beam = Box(thickness, width, length, align=(Align.MIN, Align.CENTER, Align.MIN))
    pts = [(thickness, z_catch), (thickness + undercut, z_catch), (thickness + undercut, z_catch + land),
           (thickness, length)]
    catch = extrude(Plane.XZ * Polygon(*pts, align=None), width / 2, both=True)
    return beam + catch


def snap_strain(length: float, thickness: float, deflection: float) -> float:
    """Peak strain at the root of a straight cantilever snap hook bent by ``deflection``:
    1.5 * t * y / L^2. Compare with ``ac.profile().mat.max_strain`` (PLA ~1.5 %, PETG/ABS ~2.5 %).
    Too high: make the beam longer (strain falls with length squared) or thinner."""
    return 1.5 * thickness * deflection / length**2


# --------------------------------------------------------------------------- printed threads

# ISO 261 coarse pitches
COARSE_PITCH = {"M3": 0.5, "M4": 0.7, "M5": 0.8, "M6": 1.0, "M8": 1.25, "M10": 1.5, "M12": 1.75, "M14": 2.0,
                "M16": 2.0, "M20": 2.5, "M24": 3.0, "M30": 3.5, "M36": 4.0}


def thread(size: str | float, length: float, *, pitch: float | None = None, internal: bool = False,
           clearance: float | None = None, chamfer: str | bool = "top") -> Part:
    """ISO metric thread (60 deg, right hand) for printing.

    ``internal=False``: a threaded rod to ADD, standing on z=0 and running up ``length``. Its radius
    is the basic profile minus ``clearance``.
    ``internal=True``: a CUTTER for a threaded hole (nut), starting at z=0 and going down, like the
    other cutters. Its radius is the basic profile plus ``clearance`` plus ``hole_comp`` / 2.
    ``clearance`` is radial, per side; default ``fit("slip")``. Printed parts mate with each other or
    with metal hardware this way.

    ``chamfer``: lead-in on a bolt, sloped like the flanks so the first turn has no feather edge.
    "top" (default: the bottom usually joins a head), "both", or False. For a threaded hole, cut
    ``thread_countersink`` at each end FIRST, then the thread (the other order trips the kernel)::

        nut -= Pos(0, 0, h) * lib.thread_countersink("M12")
        nut -= Rot(180, 0, 0) * lib.thread_countersink("M12")      # bottom face at z=0
        nut -= Pos(0, 0, h) * lib.thread("M12", h, internal=True)

    To mesh two threads in an assembly, turn one with ``thread_turn``: ``dz`` is how far its thread's
    own z=0 sits above the other's, counting every ``Pos`` it went through (cutter placement + part
    placement).

    Flank gap = half the total radial clearance (default 0.2 + 0.2 + hole_comp / 2 -> ~0.24 mm).

    ``size``: "M12" (coarse pitch) or a diameter with ``pitch=``. Threads print best with the axis
    vertical. Below ~M6 use heat-set inserts or ``tap_hole`` instead: the teeth are smaller than the
    nozzle. Down-facing flanks stick out 0.54 x pitch; for pitch > 1.85 mm pass a bigger ``ledge`` to
    ``require.max_overhang``.
    """
    if isinstance(size, str):
        key = size.upper()
        if pitch is None:
            if key not in COARSE_PITCH:
                raise ValueError(f"no coarse pitch for {size!r}; pass pitch= (known: {', '.join(COARSE_PITCH)})")
            pitch = COARSE_PITCH[key]
        d = float(key.lstrip("M"))
    else:
        d = float(size)
        if pitch is None:
            raise ValueError("thread with a numeric diameter needs pitch=")
    c = fit("slip") if clearance is None else clearance
    offset = c + _comp() / 2 if internal else -c
    ends = {True: "top", False: None, None: None, "top": "top", "both": "both"}[chamfer]
    return _thread_solid(d / 2 + offset, pitch, length, -length if internal else 0.0, internal,
                         None if internal else ends)


def _thread_solid(rmaj: float, P: float, length: float, z0: float, internal: bool, chamfer: str | None) -> Part:
    """Core cylinder + one helical tooth (basic ISO profile), trimmed to z0..z0+length.

    The tooth is a sweep of its axial profile along a helix: a few long faces, light to mesh and
    boolean. The helix is anchored so the tooth crosses angle 0 at whole multiples of the pitch: any
    two threads of the same pitch line up after ``thread_turn``.

    OpenCascade's fuse of a helical sweep with a cylinder is fickle: whether it merges depends on
    where the cylinder's seam meets the helix and how far the tooth reaches into the core, so try a
    few of each and keep the first result that is one solid of the right volume.
    """
    from build123d import Box, Helix, Location, sweep

    H = math.sqrt(3) / 2 * P
    depth = 5 * H / 8
    rmin = rmaj - depth
    top = z0 + length
    start = math.floor(z0 / P) * P - P
    span = top + P - start
    # expected volume: core + trapezoid tooth (P/8 crest, 3P/4 root) swept round its centroid
    a_tooth = (P / 8 + 3 * P / 4) / 2 * depth
    r_c = rmin + depth * (3 * P / 4 + 2 * P / 8) / (3 * (3 * P / 4 + P / 8))
    want = math.pi * rmin**2 * length + a_tooth * 2 * math.pi * r_c * length / P
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    trim = Pos(0, 0, z0) * Box(4 * rmaj, 4 * rmaj, length, align=up)
    helix = Helix(P, span, rmin, center=(0, 0, start))
    for seam, ov in ((0, 0.02), (180, 0.02), (90, 0.02), (37, 0.02), (0, 0.05), (180, 0.05), (90, 0.05),
                     (37, 0.05)):
        # where the cylinder's seam line crosses the helix decides whether OCC merges them
        core = Pos(0, 0, start) * Rot(0, 0, seam) * Cylinder(rmin, span, align=up)
        hb = 3 * P / 8 + ov * math.tan(math.radians(30))
        pts = [(rmin - ov, hb), (rmaj, P / 16), (rmaj, -P / 16), (rmin - ov, -hb)]
        prof = Location((0, 0, start)) * (Plane.XZ * Polygon(*pts, align=None))
        try:
            rod = (core + sweep(prof, path=helix, is_frenet=True)) & trim
        except Exception:  # noqa: BLE001 - try the next combination
            continue
        if not (len(rod.solids()) == 1 and rod.is_valid and abs(rod.volume - want) <= 0.05 * want):
            continue
        if not chamfer or internal:
            return rod
        done = _thread_chamfer(rod, rmaj, rmin, z0, top, chamfer)
        if done is not None:
            return done
    raise RuntimeError(f"thread: the kernel could not build a clean d{2 * rmaj:.2f} x {P} thread; "
                       "try a slightly different length or clearance, or chamfer=False")


def _thread_chamfer(rod, rmaj: float, rmin: float, z0: float, top: float, ends: str):
    """Lead-in cone(s) sloped 30 deg from horizontal, parallel to the thread flanks: the tooth runs
    out without a feather edge (a 45 deg chamfer leaves a 15 deg sliver along the first turn).
    Cut with one revolved envelope; cones fused piecewise break the helical faces."""
    from build123d import Axis, revolve

    h = (rmaj - rmin) * math.tan(math.radians(30))
    r_out = rmaj + 0.01
    pts = [(0, z0)]
    pts += [(rmin, z0), (r_out, z0 + h)] if ends == "both" else [(r_out, z0)]
    pts += [(r_out, top - h), (rmin, top), (0, top)]
    base = rod.volume
    env = revolve(Plane.XZ * Polygon(*pts, align=None), Axis.Z)
    try:
        rod = rod & env
    except Exception:  # noqa: BLE001
        return None
    if len(rod.solids()) == 1 and rod.is_valid and base * 0.9 <= rod.volume <= base * 1.001:
        return rod
    return None


def thread_countersink(size: str | float, *, pitch: float | None = None, clearance: float | None = None,
                       angle: float = 120.0) -> Part:
    """Countersink for the end of a threaded hole (cutter: starts 0.3 mm above z=0, goes down).
    ``angle`` is the included angle; 120 deg matches the 60 deg thread so no feather edge is left.
    Cut it before ``thread(..., internal=True)``."""
    if isinstance(size, str):
        pitch = pitch or COARSE_PITCH[size.upper()]
        size = float(size.upper().lstrip("M"))
    if pitch is None:
        raise ValueError("thread_countersink with a numeric diameter needs pitch=")
    c = fit("slip") if clearance is None else clearance
    rmaj = float(size) / 2 + c + _comp() / 2
    rmin = rmaj - 5 * math.sqrt(3) / 2 * pitch / 8
    e = 0.3
    r_top = rmaj + e
    h = (r_top - rmin) / math.tan(math.radians(angle / 2))
    return Pos(0, 0, e) * Cone(r_top, rmin, h, align=(Align.CENTER, Align.CENTER, Align.MAX))


def thread_turn(dz: float, size_or_pitch: str | float) -> float:
    """Degrees to turn a thread about its axis after moving it up by ``dz`` so it meshes with one that
    was not moved, e.g. a nut placed on a bolt in an assembly::

        nut = Pos(0, 0, 8) * Rot(0, 0, lib.thread_turn(8, "M12")) * nut_blank_with_thread
    """
    P = COARSE_PITCH[size_or_pitch.upper()] if isinstance(size_or_pitch, str) else float(size_or_pitch)
    return (360.0 * dz / P) % 360.0


def thread_minor_d(size: str | float, pitch: float | None = None) -> float:
    """Basic minor diameter: d - 1.0825 x pitch (the core of a bolt, the bore of a nut)."""
    if isinstance(size, str):
        pitch = pitch or COARSE_PITCH[size.upper()]
        size = float(size.upper().lstrip("M"))
    return float(size) - 1.0825 * pitch
