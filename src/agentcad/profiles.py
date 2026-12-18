"""Printer and material profiles.

All lengths are millimetres. Values are sensible defaults for FDM printing;
users can override any of them with ``agentcad.printer(...)`` keyword args.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

# name -> (bed x, bed y, max z)
PRINTERS: dict[str, tuple[float, float, float]] = {
    "bambu-x1": (256, 256, 256),
    "bambu-p1s": (256, 256, 256),
    "bambu-a1": (256, 256, 256),
    "bambu-a1-mini": (180, 180, 180),
    "bambu-h2d": (325, 320, 325),
    "prusa-mk4": (250, 210, 220),
    "prusa-core-one": (250, 220, 270),
    "prusa-mini": (180, 180, 180),
    "prusa-xl": (360, 360, 360),
    "ender-3": (220, 220, 250),
    "ender-3-v3": (220, 220, 250),
    "voron-2.4-350": (350, 350, 340),
    "generic": (200, 200, 200),
}


@dataclass(frozen=True)
class Material:
    name: str
    density: float  # g/cm^3
    max_overhang: float  # degrees from vertical that print cleanly without support
    min_wall: float  # recommended minimum wall, mm (before nozzle rules)
    # Per-side clearances between two printed (or printed + bought) parts, mm.
    fits: dict[str, float] = field(default_factory=dict)


_FITS_RIGID = {"press": 0.05, "snug": 0.10, "slip": 0.20, "loose": 0.35}

MATERIALS: dict[str, Material] = {
    "pla": Material("pla", 1.24, 50, 0.8, dict(_FITS_RIGID)),
    "petg": Material("petg", 1.27, 45, 0.8, {"press": 0.08, "snug": 0.12, "slip": 0.22, "loose": 0.40}),
    "abs": Material("abs", 1.04, 45, 1.0, {"press": 0.08, "snug": 0.12, "slip": 0.22, "loose": 0.40}),
    "asa": Material("asa", 1.07, 45, 1.0, {"press": 0.08, "snug": 0.12, "slip": 0.22, "loose": 0.40}),
    "pa-cf": Material("pa-cf", 1.15, 45, 1.0, {"press": 0.08, "snug": 0.12, "slip": 0.22, "loose": 0.40}),
    "tpu": Material("tpu", 1.21, 35, 1.2, {"press": 0.0, "snug": 0.10, "slip": 0.25, "loose": 0.45}),
}


@dataclass(frozen=True)
class Profile:
    printer: str = "generic"
    material: str = "pla"
    bed: tuple[float, float, float] = PRINTERS["generic"]
    nozzle: float = 0.4
    layer: float = 0.2
    # Printed holes come out smaller than modelled. Added to hole diameters made
    # with agentcad.lib helpers.
    hole_comp: float = 0.15

    @property
    def mat(self) -> Material:
        return MATERIALS[self.material]

    @property
    def min_wall(self) -> float:
        # Two perimeters is the practical floor for a solid wall.
        return max(self.mat.min_wall, 2 * self.nozzle)

    def fit(self, kind: str) -> float:
        fits = self.mat.fits
        if kind not in fits:
            raise ValueError(f"unknown fit {kind!r}; use one of {sorted(fits)}")
        return fits[kind]

    def to_dict(self) -> dict:
        return {
            "printer": self.printer,
            "material": self.material,
            "bed_mm": list(self.bed),
            "nozzle_mm": self.nozzle,
            "layer_mm": self.layer,
            "hole_comp_mm": self.hole_comp,
            "min_wall_mm": self.min_wall,
            "max_overhang_deg": self.mat.max_overhang,
            "fits_mm_per_side": dict(self.mat.fits),
        }


def make_profile(printer: str = "generic", material: str = "pla", **overrides) -> Profile:
    printer = printer.lower()
    material = material.lower()
    if printer not in PRINTERS and "bed" not in overrides:
        raise ValueError(f"unknown printer {printer!r}; known: {', '.join(sorted(PRINTERS))} (or pass bed=(x, y, z))")
    if material not in MATERIALS:
        raise ValueError(f"unknown material {material!r}; known: {', '.join(sorted(MATERIALS))}")
    p = Profile(printer=printer, material=material, bed=PRINTERS.get(printer, PRINTERS["generic"]))
    return replace(p, **overrides) if overrides else p
