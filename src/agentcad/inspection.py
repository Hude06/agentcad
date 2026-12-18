"""`agentcad inspect`, `export` and `diff`: numbers about the model, files out, and version comparison."""

from __future__ import annotations

import os
import warnings

from . import analysis as A
from .registry import Model


def inspect_model(m: Model, *, parts: list[str] | None = None, deep: bool = True) -> dict:
    prof = m.profile
    out = {"file": os.path.basename(m.file or ""), "profile": prof.to_dict(), "parts": {}}
    for name in parts or list(m.parts):
        p = m.get_part(name)
        s = p.shape
        d = A.basic(s, prof.mat.density if p.printed else None)
        d["printed"] = p.printed
        d["source"] = str(p.source)
        d["holes"] = m.cached(("holes", name), lambda s=s: A.holes(s))
        if deep and p.printed:
            ps = p.print_shape
            if p.print_rot:
                d["print_rot"] = list(p.print_rot)
            mesh = m.cached(("print_mesh", name), lambda ps=ps: A.to_mesh(ps))
            w = A.wall_thickness(mesh, threshold=prof.min_wall)
            w.at = p.to_model(w.at)
            for t in w.thin_spots:
                t["at"] = p.to_model(t["at"])
            d["min_wall"] = {"mm": A.rnd(w.min, 3), "at": w.at, "p05_mm": A.rnd(w.p05, 3),
                             "below_profile_min": w.thin_spots}
            o = A.overhangs(mesh, prof.mat.max_overhang, 10.0)
            for r in o["regions"]:
                r["center"] = p.to_model(r["center"])
            d["overhangs"] = {"limit_deg": o["max_angle_deg"], "needs_support": o["problem_regions"][:8],
                              "bridges": [r for r in o["regions"] if r["kind"] == "bridge"][:8]}
            d["bed_contact_mm2"] = A.rnd(A.first_layer_area(ps), 2)
        d["features"] = [f.to_dict() for f in m.features.values() if f.part == name]
        out["parts"][name] = d
    return out


def export(m: Model, out_dir: str, fmt: str, *, parts: list[str] | None = None, combined: bool = True,
           include_hardware: bool = False, pose: str = "print") -> list[str]:
    """Write files. ``pose="print"`` (default) lays each part on the bed in its print orientation;
    ``pose="model"`` keeps assembly coordinates (use for STEP into other CAD).

    Parts in the same ``group`` stay together as one object in their assembly positions.
    """
    from build123d import Compound, Mesher, Pos, export_step, export_stl

    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(m.file or "model"))[0]
    names = parts or [n for n, p in m.parts.items() if p.printed or include_hardware]
    units = _units(m, names)
    written = []

    def shape_of(n):
        p = m.get_part(n)
        return p.print_shape if pose == "print" and p.printed else p.shape

    def unit_name(u):
        g = m.get_part(u[0]).group
        return g if g and len(u) > 1 else u[0]

    def unit_shape(u):
        return shape_of(u[0]) if len(u) == 1 else Compound([shape_of(n) for n in u])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if fmt == "3mf":
            if combined:
                path = os.path.join(out_dir, f"{base}.3mf")
                mesher = Mesher()
                offsets = plate_layout(m, units)["offsets"] if pose == "print" else [(0, 0)] * len(units)
                for u, (dx, dy) in zip(units, offsets):
                    for n in u:
                        mesher.add_shape(Pos(dx, dy, 0) * shape_of(n), linear_deflection=0.01,
                                         angular_deflection=0.1, part_number=n)
                mesher.write(path)
                written.append(path)
            else:
                for u in units:
                    path = os.path.join(out_dir, f"{base}-{unit_name(u)}.3mf")
                    mesher = Mesher()
                    for n in u:
                        mesher.add_shape(shape_of(n), linear_deflection=0.01, angular_deflection=0.1,
                                         part_number=n)
                    mesher.write(path)
                    written.append(path)
        elif fmt == "stl":
            for u in units:
                path = os.path.join(out_dir, f"{base}-{unit_name(u)}.stl")
                export_stl(unit_shape(u), path, tolerance=0.01, angular_tolerance=0.1)
                written.append(path)
        elif fmt == "step":
            for n in names:
                path = os.path.join(out_dir, f"{base}-{n}.step")
                export_step(m.get_part(n).shape if pose == "model" else shape_of(n), path)
                written.append(path)
        else:
            raise ValueError(f"unknown format {fmt!r}; use 3mf, stl or step")
    return written


def _units(m: Model, names: list[str]) -> list[list[str]]:
    """Group the selected part names into plate objects (a group = one object)."""
    out, seen = [], set()
    for n in names:
        if n in seen:
            continue
        p = m.get_part(n)
        u = [r.name for r in p.members if r.name in names] if p.group and p.printed else [n]
        seen.update(u)
        out.append(u)
    return out


def plate_layout(m: Model, units: list[list[str]] | None = None, gap: float = 5.0) -> dict:
    """Pack plate objects in rows across the bed. Returns XY offsets and the plate's total size."""
    if units is None:
        units = m.print_units()
    bed_x, bed_y = m.profile.bed[0], m.profile.bed[1]
    boxes = []
    for u in units:
        bbs = [m.get_part(n).print_shape.bounding_box() for n in u]
        boxes.append((min(b.min.X for b in bbs), min(b.min.Y for b in bbs),
                      max(b.max.X for b in bbs), max(b.max.Y for b in bbs)))
    offsets, x, y, row_h, width = [], 0.0, 0.0, 0.0, 0.0
    for x0, y0, x1, y1 in boxes:
        w, h = x1 - x0, y1 - y0
        if x > 0 and x + w > bed_x + 1e-6:  # start a new row
            x, y, row_h = 0.0, y + row_h + gap, 0.0
        offsets.append((x - x0, y - y0))
        width = max(width, x + w)
        x += w + gap
        row_h = max(row_h, h)
    depth = y + row_h
    return {"offsets": offsets, "size": [width, depth], "fits": width <= bed_x + 1e-6 and depth <= bed_y + 1e-6}


# ----------------------------------------------------------------------------- diff

def _flat(d, prefix=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(d, list) and d and all(isinstance(x, (int, float)) for x in d) and len(d) <= 3:
        for i, v in enumerate(d):
            out[f"{prefix}[{'xyz'[i] if len(d) == 3 else i}]"] = v
    else:
        out[prefix] = d
    return out


def diff(a: dict, b: dict, *, eps: float = 1e-3) -> dict:
    """Compare two inspect results part by part."""
    res = {"added_parts": [], "removed_parts": [], "changed": {}}
    pa, pb = a["parts"], b["parts"]
    res["added_parts"] = [n for n in pb if n not in pa]
    res["removed_parts"] = [n for n in pa if n not in pb]
    skip = ("source", "holes", "features", "overhangs", "min_wall.at", "min_wall.below_profile_min")
    for n in pa:
        if n not in pb:
            continue
        fa, fb = _flat(pa[n]), _flat(pb[n])
        ch = {}
        for k in sorted(set(fa) | set(fb)):
            if any(k == s or k.startswith(s + ".") or k.startswith(s + "[") for s in skip):
                continue
            va, vb = fa.get(k), fb.get(k)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and not isinstance(va, bool):
                if abs(vb - va) > eps:
                    ch[k] = {"from": va, "to": vb, "delta": A.rnd(vb - va)}
            elif va != vb:
                ch[k] = {"from": va, "to": vb}
        ha = {(h["diameter"], tuple(h["center"])) for h in pa[n].get("holes", [])}
        hb = {(h["diameter"], tuple(h["center"])) for h in pb[n].get("holes", [])}
        if ha != hb:
            ch["holes"] = {"removed": [{"d": d, "center": list(c)} for d, c in sorted(ha - hb)],
                           "added": [{"d": d, "center": list(c)} for d, c in sorted(hb - ha)]}
        fa_ = {f["ref"]: f for f in pa[n].get("features", [])}
        fb_ = {f["ref"]: f for f in pb[n].get("features", [])}
        fch = {}
        for ref in set(fa_) | set(fb_):
            if fa_.get(ref) != fb_.get(ref):
                fch[ref] = {"from": fa_.get(ref), "to": fb_.get(ref)}
        if fch:
            ch["features"] = fch
        na = len(pa[n].get("overhangs", {}).get("needs_support", []))
        nb = len(pb[n].get("overhangs", {}).get("needs_support", []))
        if na != nb:
            ch["overhang_regions_needing_support"] = {"from": na, "to": nb}
        if ch:
            res["changed"][n] = ch
    return res
