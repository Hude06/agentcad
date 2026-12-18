"""Global state collected while a model file runs.

A model file calls ``agentcad.part``, ``agentcad.feature`` and
``agentcad.require.*``. Those calls land here; the CLI then reads this state to
run checks, render and export.
"""

from __future__ import annotations

import inspect
import os
from dataclasses import dataclass, field
from typing import Any, Callable

from .profiles import Profile, make_profile


@dataclass
class Source:
    file: str
    line: int

    def __str__(self) -> str:
        return f"{os.path.basename(self.file)}:{self.line}"


def caller_source(skip_pkg: bool = True) -> Source:
    """Find the first stack frame outside the agentcad package."""
    pkg_dir = os.path.dirname(__file__)
    for frame in inspect.stack()[1:]:
        fn = frame.filename
        if skip_pkg and os.path.dirname(os.path.abspath(fn)) == pkg_dir:
            continue
        return Source(fn, frame.lineno)
    return Source("<unknown>", 0)


@dataclass
class PartRecord:
    name: str
    shape: Any  # build123d Shape
    source: Source
    color: str | None = None
    material: str | None = None
    printed: bool = True  # False for bought parts (screws, bearings) placed in an assembly
    print_rot: tuple[float, float, float] | None = None  # rotation (deg about x, y, z) from model pose to print pose
    group: str | None = None  # parts in one group print together, keeping their assembly positions
    members: list = field(default_factory=list)  # shared list of PartRecords in the same group
    _print_shape: Any = None

    _print_loc: Any = None

    @property
    def print_shape(self):
        """The part as it sits on the build plate: rotated by ``print_rot``, centred, lowest point at z=0."""
        if self._print_shape is None:
            from build123d import Location, Pos, Rot

            rot = Rot(*self.print_rot) if self.print_rot else Location()
            s = rot * self.shape
            if self.group and len(self.members) > 1:
                # one shift for the whole group, so print-in-place parts stay interlocked
                from build123d import Compound

                bb = (rot * Compound([p.shape for p in self.members])).bounding_box()
            else:
                bb = s.bounding_box()
            shift = Pos(-(bb.min.X + bb.max.X) / 2, -(bb.min.Y + bb.max.Y) / 2, -bb.min.Z)
            self._print_loc = shift * rot
            self._print_shape = shift * s
        return self._print_shape

    def to_model(self, pt):
        """Map a point from print coordinates back to model (assembly) coordinates."""
        import numpy as np
        from build123d import Vertex

        self.print_shape  # noqa: B018 - ensures _print_loc
        if not hasattr(self, "_inv"):
            o = self._print_loc * Vertex(0, 0, 0)
            cols = [self._print_loc * Vertex(*e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
            origin = np.array([o.X, o.Y, o.Z])
            R = np.array([[c.X, c.Y, c.Z] for c in cols]).T - origin[:, None]
            self._inv = (np.linalg.inv(R), origin)
        Rinv, origin = self._inv
        return [round(float(v), 3) for v in Rinv @ (np.asarray(pt, float) - origin)]

    def to_model_many(self, pts):
        """``to_model`` for an (n, 3) array, unrounded."""
        import numpy as np

        self.to_model((0.0, 0.0, 0.0))  # builds self._inv
        Rinv, origin = self._inv
        return (np.asarray(pts, float) - origin) @ Rinv.T


@dataclass
class Feature:
    """A named point/axis on a part: hole, boss, mounting point, etc."""

    part: str
    name: str
    at: tuple[float, float, float]
    axis: tuple[float, float, float] | None
    diameter: float | None
    source: Source

    @property
    def ref(self) -> str:
        return f"{self.part}.{self.name}"

    def to_dict(self) -> dict:
        d = {"ref": self.ref, "at": [round(v, 4) for v in self.at]}
        if self.axis is not None:
            d["axis"] = [round(v, 4) for v in self.axis]
        if self.diameter is not None:
            d["diameter"] = round(self.diameter, 4)
        return d


@dataclass
class Requirement:
    kind: str
    label: str
    fn: Callable[["Model"], dict]
    source: Source
    origin: str = "model"  # "model" or path of an extra checks file


@dataclass
class Model:
    profile: Profile = field(default_factory=make_profile)
    parts: dict[str, PartRecord] = field(default_factory=dict)
    features: dict[str, Feature] = field(default_factory=dict)
    requirements: list[Requirement] = field(default_factory=list)
    file: str | None = None
    cli_overrides: dict = field(default_factory=dict)  # printer settings forced from the command line
    _cache: dict = field(default_factory=dict)

    def get_part(self, name: str) -> PartRecord:
        if name not in self.parts:
            raise KeyError(f"no part named {name!r}{_did_you_mean(name, self.parts)} (parts: {', '.join(self.parts) or 'none'})")
        return self.parts[name]

    def get_feature(self, ref: str) -> Feature:
        if ref not in self.features:
            raise KeyError(f"no feature {ref!r}{_did_you_mean(ref, self.features)} "
                           f"(features: {', '.join(self.features) or 'none'})")
        return self.features[ref]

    def print_units(self) -> list[list[str]]:
        """Printed objects on the plate: each group is one unit, every other printed part its own."""
        units: dict[str, list[str]] = {}
        for n, p in self.parts.items():
            if p.printed:
                units.setdefault(f"group:{p.group}" if p.group else n, []).append(n)
        return list(units.values())

    def cached(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]


def _did_you_mean(name: str, known) -> str:
    import difflib

    close = difflib.get_close_matches(name, list(known), n=1, cutoff=0.6)
    return f"; did you mean {close[0]!r}?" if close else ""


_current = Model()


def current() -> Model:
    return _current


def reset(**cli_overrides) -> Model:
    global _current
    overrides = {k: v for k, v in cli_overrides.items() if v is not None}
    _current = Model(profile=make_profile(**overrides), cli_overrides=overrides)
    return _current
