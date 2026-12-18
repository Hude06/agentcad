"""Geometry measurements used by checks, inspect and render.

Exact B-rep queries (distances, holes, faces) come from build123d/OpenCascade.
Sampled measurements (wall thickness, overhangs) use a fine triangle mesh.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import trimesh

R = 4  # decimals in reports


def rnd(x, n: int = R):
    if isinstance(x, (list, tuple, np.ndarray)):
        return [rnd(v, n) for v in x]
    return round(float(x), n) + 0.0  # + 0.0 turns -0.0 into 0.0


def vec(v) -> list[float]:
    return [float(v.X), float(v.Y), float(v.Z)]


# ---------------------------------------------------------------- meshing

def to_mesh(shape, tolerance: float | None = None) -> trimesh.Trimesh:
    bb = shape.bounding_box()
    diag = math.dist((bb.min.X, bb.min.Y, bb.min.Z), (bb.max.X, bb.max.Y, bb.max.Z))
    tol = tolerance or min(0.05, max(0.005, diag * 0.0005))
    verts, tris = shape.tessellate(tol, 0.15)
    v = np.array([[p.X, p.Y, p.Z] for p in verts], dtype=float)
    f = np.array(tris, dtype=np.int64).reshape(-1, 3)
    mesh = trimesh.Trimesh(v, f, process=True)
    # Tessellation of separate faces can leave seams; merge and orient.
    mesh.merge_vertices()
    trimesh.repair.fix_normals(mesh)
    return mesh


# ---------------------------------------------------------------- basics

def basic(shape, density: float | None = None) -> dict:
    bb = shape.bounding_box()
    vol = float(shape.volume)
    d = {
        "bbox": {
            "min": rnd([bb.min.X, bb.min.Y, bb.min.Z]),
            "max": rnd([bb.max.X, bb.max.Y, bb.max.Z]),
            "size": rnd([bb.size.X, bb.size.Y, bb.size.Z]),
        },
        "volume_mm3": rnd(vol, 2),
        "surface_area_mm2": rnd(float(shape.area), 2),
        "solids": len(shape.solids()),
        "faces": len(shape.faces()),
        "edges": len(shape.edges()),
        "valid": bool(shape.is_valid),
    }
    if density:
        d["mass_g"] = rnd(vol / 1000.0 * density, 2)
    return d


# ---------------------------------------------------------------- holes

def holes(shape) -> list[dict]:
    """Concave cylindrical faces = holes and bores. Merged when they share an axis and radius."""
    from build123d import GeomType

    found: list[dict] = []
    for f in shape.faces().filter_by(GeomType.CYLINDER):
        try:
            if not f.is_circular_concave:
                continue
        except Exception:
            continue
        ax = f.axis_of_rotation
        d = 2 * f.radius
        direction = np.array(vec(ax.direction))
        direction = direction / np.linalg.norm(direction)
        # canonical direction so +z/-z holes compare equal
        if direction[np.argmax(np.abs(direction))] < 0:
            direction = -direction
        bb = f.bounding_box()
        lo = np.array([bb.min.X, bb.min.Y, bb.min.Z])
        hi = np.array([bb.max.X, bb.max.Y, bb.max.Z])
        center = (lo + hi) / 2
        origin = np.array(vec(ax.position))
        # project the face centre onto the axis line -> point on axis at mid-depth
        t = float(np.dot(center - origin, direction))
        mid = origin + t * direction
        depth = float(np.dot(hi - lo, np.abs(direction)))
        try:
            u0, u1, _, _ = f._uv_bounds()
            span = abs(u1 - u0)
        except Exception:
            span = 2 * math.pi
        merged = False
        for h in found:
            if abs(h["diameter"] - d) < 1e-3 and np.allclose(h["_dir"], direction, atol=1e-4):
                off = mid - h["_mid"]
                perp = off - np.dot(off, direction) * direction
                if np.linalg.norm(perp) < 1e-3:
                    # same axis: extend
                    lo_t = min(h["_t0"], float(np.dot(mid - h["_mid"], direction)) - depth / 2)
                    hi_t = max(h["_t1"], float(np.dot(mid - h["_mid"], direction)) + depth / 2)
                    h["_t0"], h["_t1"] = lo_t, hi_t
                    t_mid = float(np.dot(mid - h["_mid"], direction))
                    h["_spans"].append((t_mid - depth / 2, t_mid + depth / 2, span))
                    merged = True
                    break
        if not merged:
            found.append({"diameter": d, "_dir": direction, "_mid": mid, "_t0": -depth / 2, "_t1": depth / 2,
                          "_spans": [(-depth / 2, depth / 2, span)]})
    out = []
    for h in found:
        # A hole wraps (nearly) all the way round; a teardrop keeps ~270 deg. Concave fillets in inside
        # corners are ~90 deg arcs and slot ends 180 deg: those are not holes.
        spans = h["_spans"]
        arc = max(sum(sp for a, b, sp in spans if a < hi_ - 1e-6 and b > lo_ + 1e-6) for lo_, hi_, _ in spans)
        if arc < math.radians(200):
            continue
        mid = h["_mid"] + (h["_t0"] + h["_t1"]) / 2 * h["_dir"]
        out.append({
            "diameter": rnd(h["diameter"]),
            "axis": rnd(h["_dir"]),
            "center": rnd(mid),
            "depth": rnd(h["_t1"] - h["_t0"]),
            "arc_deg": rnd(min(360.0, math.degrees(arc)), 1),
        })
    out.sort(key=lambda h: (h["center"][2], h["center"][1], h["center"][0]))
    return out


# ---------------------------------------------------------------- wall thickness

@dataclass
class WallResult:
    min: float
    at: list[float]
    p05: float
    samples: int
    thin_spots: list[dict]


def wall_thickness(mesh: trimesh.Trimesh, threshold: float | None = None, max_samples: int = 60000,
                   ignore_mask=None) -> WallResult:
    """Sample the surface, shoot a ray inward along -normal, measure distance to the opposite side.

    Samples are spaced about threshold/2 apart (0.25..1.5 mm) so tapering ribs, lips and knife edges
    get points near their thin end, plus every centroid of small triangles (small features).

    Only opposite faces within 45 deg of parallel count: a wall, a fin, a rib tapering slowly.
    Where faces meet at a wider angle (a sharp corner, a 60 deg thread tooth) the point is a tip,
    not a thin wall. ``ignore_mask(points) -> bool array`` drops samples (e.g. a threaded zone).
    """
    spacing = float(np.clip((threshold or 1.0) / 2, 0.25, 1.5))
    n = int(np.clip(mesh.area / spacing**2, 2000, max_samples))
    pts, idx = trimesh.sample.sample_surface(mesh, n, seed=1)
    normals = mesh.face_normals[idx]
    small = np.argsort(mesh.area_faces)[: max_samples // 4]
    pts = np.vstack([pts, mesh.triangles_center[small]])
    normals = np.vstack([normals, mesh.face_normals[small]])
    eps = 1e-4
    origins = pts - normals * eps
    dirs = -normals
    locs, ray_idx, tri_idx = mesh.ray.intersects_location(origins, dirs, multiple_hits=False)
    if len(ray_idx) == 0:
        return WallResult(float("inf"), [0, 0, 0], float("inf"), 0, [])
    # Only count the far side when it faces back at us (normals > 135 deg apart, faces within 45 deg
    # of parallel): a wall or a slowly tapering rib. Near a corner or a thread tooth the ray hits a
    # face at a wide angle; that is a tip, not a thin wall.
    opposite = np.einsum("ij,ij->i", normals[ray_idx], mesh.face_normals[tri_idx]) < -0.7071
    ray_idx, locs = ray_idx[opposite], locs[opposite]
    dist = np.full(len(origins), np.inf)
    d = np.linalg.norm(locs - origins[ray_idx], axis=1) + eps
    np.minimum.at(dist, ray_idx, d)
    valid = np.isfinite(dist) & (dist > 1e-3)
    if ignore_mask is not None:
        valid &= ~ignore_mask(pts)
    if not valid.any():
        return WallResult(float("inf"), [0, 0, 0], float("inf"), 0, [])
    vd = dist[valid]
    vp = pts[valid]
    i = int(np.argmin(vd))
    thin = []
    if threshold is not None:
        bad = np.where(vd < threshold)[0]
        # cluster on a 2 mm grid so we report regions, not thousands of points
        seen: dict[tuple, dict] = {}
        for j in bad[np.argsort(vd[bad])]:
            key = tuple(np.floor(vp[j] / 2.0).astype(int))
            if key not in seen:
                seen[key] = {"at": rnd(vp[j], 2), "thickness": rnd(vd[j], 3)}
        thin = list(seen.values())[:8]
    return WallResult(float(vd[i]), rnd(vp[i], 2), float(np.percentile(vd, 5)), int(valid.sum()), thin)


# ---------------------------------------------------------------- overhangs & bridges

def overhangs(mesh: trimesh.Trimesh, max_angle: float, max_bridge: float, bed_tol: float = 0.05,
              min_area: float = 0.5, ledge: float = 1.0) -> dict:
    """Downward-facing regions. Angle is measured from vertical: wall = 0°, ceiling = 90°.

    Each region steeper than ``max_angle`` is measured against the near-vertical walls that hold it up:

    - ``bridge``: held on two opposite sides, span <= ``max_bridge`` (flat ceilings, round pins). OK.
    - ``small``: sticks out at most ``ledge`` mm from its support, or is a strip at most ``ledge`` mm
      wide (thread flanks, short lips, chamfer run-outs). OK.
    - ``long_bridge``: held on two sides but the span is too long. Problem.
    - ``overhang`` (sloped) / ``ledge`` (flat): held on one side, sticks out more than ``ledge``. Problem.
    - ``unsupported``: nothing holds it up (floating ceiling, hole top without teardrop). Problem.

    ``center`` is the worst point of the region, on its surface: the point farthest from support.
    """
    nz = mesh.face_normals[:, 2]
    angle = np.degrees(np.arcsin(np.clip(-nz, -1, 1)))
    zmin = mesh.bounds[0][2]
    tri_zmax = mesh.triangles[:, :, 2].max(axis=1)
    on_bed = tri_zmax <= zmin + bed_tol
    down = (angle > max_angle + 0.5) & ~on_bed  # 0.5 deg slack for tessellation
    regions = []
    if down.any():
        idx = np.where(down)[0]
        adj = mesh.face_adjacency
        mask = down[adj[:, 0]] & down[adj[:, 1]]
        comps = trimesh.graph.connected_components(adj[mask], nodes=idx, min_len=1)
        for comp in comps:
            comp = np.asarray(comp)
            area = float(mesh.area_faces[comp].sum())
            if area < min_area:
                continue
            tri = mesh.triangles[comp].reshape(-1, 3)
            max_a = float(angle[comp].max())
            flat = float(np.average(angle[comp], weights=mesh.area_faces[comp])) >= 80
            sup = _support(mesh, comp, max_bridge, max_angle)
            if sup["width"] <= ledge + 1e-6:
                kind, ok = "small", True  # a narrow strip: thread flanks, the run-out of a chamfer
            elif sup["reach"] == float("inf"):
                kind, ok = "unsupported", False
            elif sup["span"] is not None:
                kind, ok = ("bridge", True) if sup["span"] <= max_bridge + 1e-6 else ("long_bridge", False)
            elif sup["reach"] <= ledge + 1e-6:
                kind, ok = "small", True
            else:
                kind, ok = ("ledge" if flat else "overhang"), False
            regions.append({
                "kind": kind,
                "ok": ok,
                "area_mm2": rnd(area, 2),
                "max_angle_deg": rnd(max_a, 1),
                "reach_mm": rnd(sup["reach"], 2) if np.isfinite(sup["reach"]) else None,
                "width_mm": rnd(sup["width"], 2) if np.isfinite(sup["width"]) else None,
                "span_mm": rnd(sup["span"], 2) if sup["span"] is not None else None,
                "z": rnd(tri[:, 2].min(), 2),
                "center": rnd(sup["worst"], 2),
            })
    regions.sort(key=lambda r: -r["area_mm2"])
    return {
        "max_angle_deg": max_angle,
        "max_bridge_mm": max_bridge,
        "ledge_mm": ledge,
        "regions": regions,
        "problem_regions": [r for r in regions if not r["ok"]],
    }


def _support(mesh: trimesh.Trimesh, comp, max_bridge: float, max_angle: float) -> dict:
    """How a downward region is held up.

    An edge of the region is supported when the face on its other side is a printable wall going
    down from it at a crease. reach = farthest any point of the region is (horizontally) from support. If the
    worst point also has support on the opposite side, the region is a bridge and span = the distance
    between the two supports through that point.
    """
    from scipy.spatial import cKDTree  # trimesh depends on scipy

    sub = mesh.submesh([comp], append=True)
    n = int(min(4000, max(200, sub.area / 0.25)))
    sampled, _ = trimesh.sample.sample_surface(sub, n, seed=2)
    P = np.vstack([sampled, mesh.triangles_center[comp]])
    worst_centroid = P[np.argmin(np.linalg.norm(P - P.mean(axis=0), axis=1))]

    inside = np.zeros(len(mesh.faces), dtype=bool)
    inside[comp] = True
    adj = mesh.face_adjacency
    a_in, b_in = inside[adj[:, 0]], inside[adj[:, 1]]
    border = a_in ^ b_in
    if not border.any():
        return {"reach": float("inf"), "span": None, "worst": worst_centroid, "width": float("inf")}
    # horizontal width of the region: twice the farthest any point is from its outline
    B = []
    for p0, p1 in mesh.vertices[mesh.face_adjacency_edges[border]]:
        k = max(2, int(np.linalg.norm(p1 - p0) / 0.25) + 1)
        B.append((p0 + np.linspace(0, 1, k)[:, None] * (p1 - p0))[:, :2])
    width = float(2 * cKDTree(np.vstack(B)).query(P[:, :2])[0].max())
    none = {"reach": float("inf"), "span": None, "worst": worst_centroid, "width": width}
    outer = np.where(a_in[border], adj[border][:, 1], adj[border][:, 0])
    inner = np.where(a_in[border], adj[border][:, 0], adj[border][:, 1])
    ev = mesh.vertices[mesh.face_adjacency_edges[border]]  # (n, 2, 3)
    edge_z = ev[:, :, 2].mean(axis=1)
    goes_down = mesh.triangles_center[outer][:, 2] < edge_z - 1e-3
    on = mesh.face_normals[outer]
    # the wall below must print on its own, and meet the region at a crease: a smooth curve (the
    # top of a round hole) only gets steeper, it is not a wall holding it up
    self_supporting = np.degrees(np.arcsin(np.clip(-on[:, 2], -1, 1))) <= max_angle + 0.5
    # facets of a tessellated curve differ by <= ~9 deg (angular deflection 0.15 rad); real creases more
    crease = np.einsum("ij,ij->i", on, mesh.face_normals[inner]) < np.cos(np.radians(12))
    # the first layer sits on the bed: edges there are held up whatever is next to them
    on_bed = edge_z <= mesh.bounds[0][2] + 0.25
    supported = (goes_down & self_supporting & crease) | on_bed
    if not supported.any():
        return none
    samples = []
    for p0, p1 in ev[supported]:
        k = max(2, int(np.linalg.norm(p1 - p0) / 0.25) + 1)
        samples.append(p0 + np.linspace(0, 1, k)[:, None] * (p1 - p0))
    S = np.vstack(samples)[:, :2]
    tree = cKDTree(S)
    d, _ = tree.query(P[:, :2])
    i = int(np.argmax(d))
    F, reach = P[i, :2], float(d[i])
    out = {"reach": reach, "span": None, "worst": P[i], "width": width}
    if reach < 1e-6:
        return out
    _, j = tree.query(F)
    u = (S[j] - F) / reach
    # support on the far side: within the bridge limit, pointing away from the nearest support
    cand = tree.query_ball_point(F, r=max(max_bridge, 2 * reach) + 1.0)
    best = None
    for k in cand:
        v = S[k] - F
        dist = float(np.linalg.norm(v))
        if dist > 1e-9 and float(np.dot(v, u)) < -0.5 * dist and (best is None or dist < best):
            best = dist
    if best is not None:
        out["span"] = reach + best
    return out


# ---------------------------------------------------------------- facing gaps

def facing_gaps(ma: trimesh.Trimesh, mb: trimesh.Trimesh, reach: float, within=None,
                max_samples: int = 40000) -> dict | None:
    """Gap from every surface point of ``ma`` to ``mb``, measured along ma's outward normal.

    Points whose normal ray does not hit ``mb`` within ``reach`` (or hits ``ma`` itself first) do
    not face ``mb`` and are skipped. Returns min/max gap and where, or None if nothing faces.
    """
    n = int(np.clip(ma.area / 0.25, 2000, max_samples))
    pts, idx = trimesh.sample.sample_surface(ma, n, seed=3)
    normals = ma.face_normals[idx]
    if within is not None:
        lo = np.array([-np.inf if v is None else v for v in within[0]], float)
        hi = np.array([np.inf if v is None else v for v in within[1]], float)
        keep = np.all((pts >= lo - 1e-6) & (pts <= hi + 1e-6), axis=1)
        pts, normals = pts[keep], normals[keep]
    if not len(pts):
        return None
    eps = 1e-4
    origins = pts + normals * eps

    def first_hit(mesh):
        dist = np.full(len(origins), np.inf)
        locs, ray, _ = mesh.ray.intersects_location(origins, normals, multiple_hits=False)
        if len(ray):
            np.minimum.at(dist, ray, np.linalg.norm(locs - origins[ray], axis=1) + eps)
        return dist

    db, da = first_hit(mb), first_hit(ma)
    faces = np.isfinite(db) & (db <= reach) & (db < da)
    # a point inside b (overlap) starts its ray inside b's material: treat as a zero gap
    inside_b = mb.contains(pts) if mb.is_watertight else np.zeros(len(pts), bool)
    g = np.where(inside_b, 0.0, db)
    faces |= inside_b
    if not faces.any():
        return None
    gv, pv = g[faces], pts[faces]
    i, j = int(np.argmin(gv)), int(np.argmax(gv))
    return {"min": float(gv[i]), "min_at": rnd(pv[i], 2), "max": float(gv[j]), "max_at": rnd(pv[j], 2),
            "samples": int(faces.sum())}


# ---------------------------------------------------------------- cross-section properties

def parse_section(spec: str):
    """'z=12' -> ('z', 12.0)."""
    try:
        axis, val = spec.split("=")
        axis = axis.strip().lower()
        assert axis in ("x", "y", "z")
        return axis, float(val)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"bad section {spec!r}; use x=..., y=... or z=...") from exc


def section_plane(axis: str, value: float):
    """Plane at ``axis=value`` (model coords) and its in-plane x/y directions."""
    from build123d import Plane

    normal = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
    xdir = {"x": (0, 1, 0), "y": (1, 0, 0), "z": (1, 0, 0)}[axis]
    origin = tuple(value if a == axis else 0.0 for a in "xyz")
    return Plane(origin=origin, x_dir=xdir, z_dir=normal)


def section_props(shape, axis: str, value: float) -> dict | None:
    """Area and bending properties of the cut through ``shape`` at ``axis=value``.

    Exact for the triangulated section: area (mm2), centroid, principal second moments I (mm4) and
    section moduli S = I / c (mm3). ``S_min`` gives the highest bending stress for a moment M (N·mm):
    sigma = M / S_min (MPa). Returns None if the plane misses the part.
    """
    from build123d import section as b_section

    plane = section_plane(axis, value)
    try:
        faces = b_section(shape, plane).faces()
    except Exception:  # noqa: BLE001
        return None
    if not faces:
        return None
    o = np.array(vec(plane.origin))
    ex, ey = np.array(vec(plane.x_dir)), np.array(vec(plane.y_dir))
    tris, pts = [], []
    for f in faces:
        verts, idx = f.tessellate(0.01, 0.1)
        v = np.array([[p.X, p.Y, p.Z] for p in verts]) - o
        uv = np.c_[v @ ex, v @ ey]
        pts.append(uv)
        tris.append(uv[np.array(idx, dtype=int).reshape(-1, 3)])
    T = np.vstack(tris)  # (n, 3, 2)
    P = np.vstack(pts)
    a = 0.5 * np.abs((T[:, 1, 0] - T[:, 0, 0]) * (T[:, 2, 1] - T[:, 0, 1])
                     - (T[:, 2, 0] - T[:, 0, 0]) * (T[:, 1, 1] - T[:, 0, 1]))
    A = float(a.sum())
    if A < 1e-9:
        return None
    c = (a[:, None] * T.mean(axis=1)).sum(axis=0) / A
    X, Y = T[:, :, 0] - c[0], T[:, :, 1] - c[1]

    def second(p, q):  # integral of p*q over each triangle, exact for linear p, q
        return a / 12 * (np.einsum("ij,ij->i", p, q) + p.sum(axis=1) * q.sum(axis=1))

    Iuu, Ivv, Iuv = float(second(Y, Y).sum()), float(second(X, X).sum()), float(second(X, Y).sum())
    # principal axes of the section
    w, vecs = np.linalg.eigh(np.array([[Ivv, -Iuv], [-Iuv, Iuu]]))
    out = {"axis": axis, "at": value, "area_mm2": rnd(A, 3), "pieces": len(faces),
           "centroid": rnd(o + c[0] * ex + c[1] * ey, 3)}
    S = []
    for k in range(2):
        # w[k] is I about the axis along vecs[:, k]^perp; stress grows with distance along vecs[:, k]
        d = vecs[:, k]
        far = float(np.abs((P - c) @ d).max())
        I = float(w[k])
        S.append((I, far, I / far if far > 1e-9 else float("inf")))
    S.sort(key=lambda t: t[2])
    out.update({"I_min_mm4": rnd(min(S[0][0], S[1][0]), 3), "I_max_mm4": rnd(max(S[0][0], S[1][0]), 3),
                "S_min_mm3": rnd(S[0][2], 3), "S_max_mm3": rnd(S[1][2], 3)})
    return out


# ---------------------------------------------------------------- bed contact

def first_layer_area(shape, tol: float = 0.01) -> float:
    from build123d import GeomType

    zmin = shape.bounding_box().min.Z
    area = 0.0
    for f in shape.faces().filter_by(GeomType.PLANE):
        bb = f.bounding_box()
        if bb.max.Z - zmin <= tol and bb.min.Z - zmin <= tol:
            n = f.normal_at()
            if n.Z < -0.999:
                area += f.area
    return area


# ---------------------------------------------------------------- pairs

def min_distance(a, b) -> tuple[float, list[float], list[float]]:
    d, pa, pb = a.distance_to_with_closest_points(b)
    return float(d), rnd(vec(pa), 3), rnd(vec(pb), 3)


def overlap_volume(a, b) -> float:
    try:
        inter = a & b
        return float(inter.volume) if inter is not None else 0.0
    except Exception:
        return 0.0


def feature_distance(fa, fb) -> float:
    pa, pb = np.array(fa.at), np.array(fb.at)
    if fa.axis is not None and fb.axis is not None:
        da = np.array(fa.axis) / np.linalg.norm(fa.axis)
        db = np.array(fb.axis) / np.linalg.norm(fb.axis)
        if abs(abs(float(np.dot(da, db))) - 1) < 1e-6:
            off = pb - pa
            return float(np.linalg.norm(off - np.dot(off, da) * da))
    return float(np.linalg.norm(pb - pa))
