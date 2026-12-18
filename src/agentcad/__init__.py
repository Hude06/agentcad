"""agentcad: CAD for AI agents, built for 3D printing.

A model file is plain Python using build123d for geometry plus four agentcad calls::

    from build123d import *
    import agentcad as ac
    from agentcad import require, lib

    ac.printer("bambu-x1", material="petg")       # optional
    plate = Box(40, 20, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate -= Pos(-12, 0, 4) * lib.clearance_hole("M3", depth=4)
    ac.part("plate", plate)                       # register output geometry
    ac.feature("plate.hole_a", at=(-12, 0, 4), axis="z", diameter=lib.clearance_d("M3"))
    require.min_wall("plate")                     # requirements, checked by `agentcad check`

All units are millimetres. Z is up; the build plate is the XY plane at the part's lowest point.
"""

from __future__ import annotations

from . import lib, require
from .profiles import MATERIALS, PRINTERS, Profile, make_profile
from .registry import Feature, Model, PartRecord, caller_source, current

__version__ = "0.1.0"

__all__ = ["part", "feature", "printer", "profile", "fit", "print_up", "section_props", "require", "lib",
           "current", "Model",
           "PRINTERS", "MATERIALS", "__version__"]


def printer(name: str = "generic", material: str = "pla", **overrides) -> Profile:
    """Set the target printer and material. Command-line flags override these."""
    m = current()
    args = {"printer": name, "material": material, **overrides}
    args.update(m.cli_overrides)
    m.profile = make_profile(**args)
    m._cache.clear()
    return m.profile


def profile() -> Profile:
    """The active printer profile (bed, nozzle, fits, hole compensation...)."""
    return current().profile


def fit(kind: str) -> float:
    """Per-side clearance in mm for the active material: 'press', 'snug', 'slip', 'loose'."""
    return current().profile.fit(kind)


def print_up(print_rot=None) -> tuple[float, float, float]:
    """The model-space direction that points UP on the printer for a part with this ``print_rot``.
    Aim teardrop tips and overhang-sensitive features at it."""
    import numpy as np
    from build123d import Rot, Vertex

    if not print_rot:
        return (0.0, 0.0, 1.0)
    rot = Rot(*print_rot)
    o = rot * Vertex(0, 0, 0)
    cols = [rot * Vertex(*e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    R = np.array([[c.X - o.X, c.Y - o.Y, c.Z - o.Z] for c in cols]).T
    v = R.T @ np.array([0.0, 0.0, 1.0])  # inverse rotation of +z
    return tuple(float(round(c, 9)) + 0.0 for c in v)


def section_props(shape, at: str) -> dict | None:
    """Area, centroid, second moments and section moduli of the cut ``at="z=12"`` through a shape.
    Bending stress (MPa) = moment (N·mm) / ``S_min_mm3``."""
    from .analysis import section_props as _sp
    from .analysis import parse_section

    ax, val = parse_section(at)
    return _sp(shape, ax, val)


def part(name: str, shape, *, color: str | None = None, printed: bool = True, print_rot=None,
         group: str | None = None):
    """Register geometry as a named output part.

    Model parts where they sit in the assembly. If a part prints in a different orientation, give
    ``print_rot=(rx, ry, rz)`` in degrees, e.g. ``(180, 0, 0)`` for a lid printed upside down. Print
    checks (overhangs, bed contact, bed fit) and exports use the print orientation.
    ``printed=False`` for bought hardware shown in an assembly (screws, bearings).
    ``group="hinge"``: parts with the same group print together as one object and keep their assembly
    positions (print-in-place hinges, captive pins, chains). They must share ``print_rot``.
    """
    from build123d import Shape

    if not isinstance(shape, Shape):
        raise TypeError(f"part {name!r}: expected a build123d shape, got {type(shape).__name__}. "
                        "In builder mode pass `builder.part`.")
    m = current()
    if name in m.parts:
        raise ValueError(f"part {name!r} registered twice ({m.parts[name].source} and {caller_source()})")
    if "." in name:
        raise ValueError("part names cannot contain '.' (used for feature refs like 'case.hole_1')")
    rot = tuple(float(v) for v in print_rot) if print_rot is not None else None
    rec = PartRecord(name, shape, caller_source(), color=color, printed=printed, print_rot=rot, group=group)
    if group is not None:
        if not printed:
            raise ValueError(f"part {name!r}: group= is for printed parts; printed=False parts are never exported")
        mates = [p for p in m.parts.values() if p.group == group]
        if mates:
            if mates[0].print_rot != rot:
                raise ValueError(f"part {name!r}: every part in group {group!r} needs the same print_rot "
                                 f"({mates[0].name} has {mates[0].print_rot}, this has {rot})")
            rec.members = mates[0].members
        rec.members.append(rec)
    m.parts[name] = rec
    return shape


def feature(ref: str, *, at, axis=None, diameter: float | None = None) -> Feature:
    """Name a point or axis on a part: ``feature("case.screw_1", at=(x, y, z), axis="z", diameter=3.55)``.

    With ``axis`` and ``diameter``, `agentcad check` verifies a matching hole exists in the geometry.
    Use refs in ``require.distance``.
    """
    from .require import _axis

    if "." not in ref:
        raise ValueError(f"feature ref {ref!r} must be 'part.name'")
    part_name, name = ref.split(".", 1)
    at = tuple(float(v) for v in at)
    if len(at) != 3:
        raise ValueError("feature 'at' must be (x, y, z)")
    f = Feature(part_name, name, at, _axis(axis), diameter, caller_source())
    current().features[ref] = f
    return f
