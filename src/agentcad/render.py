"""PNG renders made for a vision model: labelled orthographic views, dimensions, cross-sections."""

from __future__ import annotations

import math
import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection, PolyCollection  # noqa: E402

from . import analysis as A  # noqa: E402
from .registry import Model  # noqa: E402

PALETTE = ["#4C8BF5", "#F5A524", "#36B37E", "#E5484D", "#8E6FF7", "#14B8C4", "#D97706", "#64748B"]

VIEWS = {
    "iso": ((1, -1, 1), (0, 0, 1)),
    "front": ((0, -1, 0), (0, 0, 1)),
    "top": ((0, 0, 1), (0, 1, 0)),
    "right": ((1, 0, 0), (0, 0, 1)),
    "back": ((0, 1, 0), (0, 0, 1)),
    "left": ((-1, 0, 0), (0, 0, 1)),
    "bottom": ((0, 0, -1), (0, -1, 0)),
    "iso2": ((-1, 1, 1), (0, 0, 1)),
}
AXIS_NAMES = {(1, 0, 0): "+X", (-1, 0, 0): "-X", (0, 1, 0): "+Y", (0, -1, 0): "-Y", (0, 0, 1): "+Z", (0, 0, -1): "-Z"}


def _frame(direction, up):
    zd = np.array(direction, float)
    zd /= np.linalg.norm(zd)
    xd = np.cross(np.array(up, float), zd)
    xd /= np.linalg.norm(xd)
    yd = np.cross(zd, xd)
    return xd, yd, zd


def _axis_label(v) -> str:
    key = tuple(int(round(c)) for c in v)
    return AXIS_NAMES.get(key, "")


def _hex_to_rgb(h: str):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def _render_mesh(shape):
    """Mesh split into small, even triangles so painter's-order depth sorting looks right."""
    import trimesh

    mesh = A.to_mesh(shape, tolerance=None)
    max_edge = float(np.linalg.norm(mesh.extents)) / 45
    try:
        v, f = trimesh.remesh.subdivide_to_size(mesh.vertices, mesh.faces, max_edge, max_iter=6)
        mesh = trimesh.Trimesh(v, f, process=False)
    except Exception:  # noqa: BLE001
        pass
    return mesh


def _scene(m: Model, parts: list[str] | None):
    names = parts or list(m.parts)
    items = []
    for i, n in enumerate(names):
        p = m.get_part(n)
        mesh = m.cached(("render_mesh", n), lambda p=p: _render_mesh(p.shape))
        color = p.color or PALETTE[i % len(PALETTE)]
        items.append((n, p, mesh, color))
    allv = np.vstack([it[2].vertices for it in items])
    lo, hi = allv.min(axis=0), allv.max(axis=0)
    return items, lo, hi


def _draw_view(ax, m: Model, items, lo, hi, view: str, *, edges: bool, hidden: bool, labels: dict,
               markers: list, dims: bool, title: str | None = None):
    from build123d import Compound

    direction, up = VIEWS[view]
    xd, yd, zd = _frame(direction, up)
    center = (lo + hi) / 2
    cx, cy = float(center @ xd), float(center @ yd)
    is_iso = view.startswith("iso")
    light = zd * 0.8 + np.array([-0.3, 0.2, 0.6])
    light /= np.linalg.norm(light)

    polys, cols, depths = [], [], []
    for _, p, mesh, color in items:
        rgb = _hex_to_rgb(color)
        tri = mesh.triangles  # absolute coordinates so axis ticks read as model coordinates
        n = mesh.face_normals
        facing = n @ zd > 1e-6
        tri, n = tri[facing], n[facing]
        if not len(tri):
            continue
        X = tri @ xd
        Y = tri @ yd
        D = (tri @ zd).mean(axis=1)
        shade = 0.45 + 0.55 * np.clip(n @ light, 0, 1)
        c = np.clip(rgb[None, :] * shade[:, None] + 0.12 * (1 - shade[:, None]), 0, 1)
        polys.append(np.stack([X, Y], axis=-1))
        cols.append(c)
        depths.append(D)
    if polys:
        P = np.concatenate(polys)
        C = np.concatenate(cols)
        D = np.concatenate(depths)
        order = np.argsort(D)
        pc = PolyCollection(P[order], facecolors=C[order], edgecolors=C[order], linewidths=0.6)
        ax.add_collection(pc)

    if edges:
        try:
            shapes = [it[1].shape for it in items]
            comp = Compound(children=[s for s in shapes]) if len(shapes) > 1 else shapes[0]
            diag = float(np.linalg.norm(hi - lo)) or 1.0
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                out = comp.drawing_view(tuple(center + zd * diag * 10), up=tuple(up), look_at=tuple(center))

            def seg(edge_list):
                lines = []
                for e in edge_list:
                    n = 2 if e.geom_type.name == "LINE" else 24
                    pts = [e.position_at(t) for t in np.linspace(0, 1, n)]
                    lines.append([(q.X + cx, q.Y + cy) for q in pts])  # drawing_view is centred on look_at
                return lines

            if hidden and not is_iso:
                ax.add_collection(LineCollection(seg(out.hidden), colors="#9aa3ad", linewidths=0.6,
                                                 linestyles=(0, (3, 2))))
            ax.add_collection(LineCollection(seg(out.visible), colors="#1f2328", linewidths=0.8))
        except Exception:  # noqa: BLE001 - edges are a nicety; never fail a render on HLR
            pass

    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    px, py = corners @ xd, corners @ yd
    w, h = px.max() - px.min(), py.max() - py.min()
    pad = 0.18 * max(w, h, 1)
    ax.set_xlim(px.min() - pad, px.max() + pad)
    ax.set_ylim(py.min() - pad, py.max() + pad)
    ax.set_aspect("equal")

    # feature + marker labels
    def project(pt):
        q = np.array(pt, float)
        return q @ xd, q @ yd, q @ zd

    for ref, pt in labels.items():
        x, y, _ = project(pt)
        ax.plot([x], [y], marker="o", ms=4, color="#111", mec="white", mew=0.8, zorder=5)
        ax.annotate(ref, (x, y), xytext=(4, 4), textcoords="offset points", fontsize=7, color="#111",
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8), zorder=6)
    # merge markers that land on top of each other in this view so labels don't overprint
    cell = 0.04 * max(w, h, 1)
    merged: dict[tuple, list] = {}
    for pt, text in markers:
        x, y, _ = project(pt)
        key = (round(x / cell), round(y / cell))
        if key in merged:
            if text not in merged[key][2]:
                merged[key][2].append(text)
        else:
            merged[key] = [x, y, [text]]
    for i, (x, y, texts) in enumerate(merged.values()):
        ax.plot([x], [y], marker="x", ms=9, mew=2.2, color="#E5484D", zorder=7)
        ax.annotate("\n".join(texts[:3]), (x, y), xytext=(6, -10 - 12 * (i % 2)), textcoords="offset points",
                    fontsize=7, color="#B42318",
                    bbox=dict(boxstyle="round,pad=0.15", fc="#FFF1F0", ec="#E5484D", lw=0.6), zorder=8)

    if dims and not is_iso:
        hx, hy = _axis_label(xd), _axis_label(yd)
        size = hi - lo
        wx = float(abs(size @ np.abs(xd)))
        wy = float(abs(size @ np.abs(yd)))
        y0 = py.min() - pad * 0.45
        x0 = px.max() + pad * 0.45
        arrow = dict(arrowstyle="<->", color="#444", lw=0.8, shrinkA=0, shrinkB=0)
        ax.annotate("", (px.min(), y0), (px.max(), y0), arrowprops=arrow)
        ax.text((px.min() + px.max()) / 2, y0, f"{wx:.2f}", ha="center", va="bottom", fontsize=8,
                bbox=dict(fc="white", ec="none", pad=0.5))
        ax.annotate("", (x0, py.min()), (x0, py.max()), arrowprops=arrow)
        ax.text(x0, (py.min() + py.max()) / 2, f"{wy:.2f}", ha="left", va="center", fontsize=8, rotation=90,
                bbox=dict(fc="white", ec="none", pad=0.5))
        ax.set_xlabel(f"{hx} →", fontsize=8)
        ax.set_ylabel(f"{hy} →", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.grid(True, lw=0.3, alpha=0.4)
    else:
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
    ax.set_title(title or view, fontsize=10, loc="left")


def render(m: Model, out: str, *, views: list[str] | None = None, parts: list[str] | None = None,
           labels: bool = True, markers: list | None = None, edges: bool = True, hidden: bool = True,
           dims: bool = True, dpi: int = 110) -> str:
    views = views or ["iso", "front", "top", "right"]
    for v in views:
        if v not in VIEWS:
            raise ValueError(f"unknown view {v!r}; use {', '.join(VIEWS)}")
    items, lo, hi = _scene(m, parts)
    names = {it[0] for it in items}
    feats = {ref: f.at for ref, f in m.features.items() if f.part in names} if labels else {}
    n = len(views)
    cols = 2 if n > 1 else 1
    rows = math.ceil(n / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(6.2 * cols, 5.2 * rows), squeeze=False)
    for ax, v in zip(axes.flat, views):
        _draw_view(ax, m, items, lo, hi, v, edges=edges, hidden=hidden, labels=feats, markers=markers or [],
                   dims=dims)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    legend = "   ".join(f"■ {it[0]}" for it in items)
    fig.suptitle(f"{_title(m)}   units: mm   size {A.rnd(hi - lo, 2)}", fontsize=10, x=0.01, ha="left")
    for i, it in enumerate(items):
        fig.text(0.01 + 0.12 * i, 0.005, f"■ {it[0]}", color=it[3], fontsize=9, ha="left", va="bottom")
    del legend
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    return out


def _title(m: Model) -> str:
    import os

    return os.path.basename(m.file) if m.file else "model"


# ----------------------------------------------------------------------------- sections

def parse_section(spec: str):
    """'z=12' -> ('z', 12.0)."""
    try:
        axis, val = spec.split("=")
        axis = axis.strip().lower()
        assert axis in ("x", "y", "z")
        return axis, float(val)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"bad section {spec!r}; use x=..., y=... or z=...") from exc


def section(m: Model, spec: str, out: str, *, parts: list[str] | None = None, dpi: int = 120) -> dict:
    """Cut every part with a plane and draw the cut faces flat, with a mm grid and measurements."""
    from build123d import Plane, section as b_section

    axis, val = parse_section(spec)
    normal = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
    xdir = {"x": (0, 1, 0), "y": (1, 0, 0), "z": (1, 0, 0)}[axis]
    origin = tuple(val if a == axis else 0.0 for a in "xyz")
    plane = Plane(origin=origin, x_dir=xdir, z_dir=normal)
    u_i, v_i = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]
    names = parts or list(m.parts)

    fig, ax = plt.subplots(figsize=(9, 7.5))
    info = {"plane": f"{axis}={val}", "parts": {}}
    any_cut = False
    all_pts = []
    for i, n in enumerate(names):
        p = m.get_part(n)
        color = p.color or PALETTE[i % len(PALETTE)]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                sk = b_section(p.shape, plane)
                faces = sk.faces()
            except Exception:  # noqa: BLE001 - plane misses the part
                faces = []
        area = 0.0
        for f in faces:
            verts, tris = f.tessellate(0.01, 0.1)
            if not tris:
                continue
            V = np.array([[q.X, q.Y, q.Z] for q in verts])
            T = np.array(tris)
            P2 = V[:, [u_i, v_i]]
            ax.add_collection(PolyCollection(P2[T], facecolors=color, edgecolors="face", linewidths=0.4))
            for w in [f.outer_wire()] + list(f.inner_wires()):
                for e in w.edges():
                    k = 2 if e.geom_type.name == "LINE" else 48
                    pts = np.array([[q.X, q.Y, q.Z] for q in (e.position_at(t) for t in np.linspace(0, 1, k))])
                    ax.plot(pts[:, u_i], pts[:, v_i], color="#1f2328", lw=0.9)
            area += f.area
            all_pts.append(P2)
            any_cut = True
        if faces:
            bb = sk.bounding_box()
            lo = np.array([bb.min.X, bb.min.Y, bb.min.Z])
            hi = np.array([bb.max.X, bb.max.Y, bb.max.Z])
            info["parts"][n] = {"area_mm2": A.rnd(area, 2),
                                "extent": {"xyz"[u_i]: A.rnd([lo[u_i], hi[u_i]], 3),
                                           "xyz"[v_i]: A.rnd([lo[v_i], hi[v_i]], 3)}}
            ax.plot([], [], "s", color=color, label=n)
    if not any_cut:
        plt.close(fig)
        info["empty"] = True
        return info
    pts = np.vstack(all_pts)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    pad = 0.08 * max(*(hi - lo), 1)
    ax.set_xlim(lo[0] - pad, hi[0] + pad)
    ax.set_ylim(lo[1] - pad, hi[1] + pad)
    ax.set_aspect("equal")
    span = max(*(hi - lo))
    step = _nice_step(span / 12)
    ax.xaxis.set_major_locator(plt.MultipleLocator(step))
    ax.yaxis.set_major_locator(plt.MultipleLocator(step))
    ax.xaxis.set_minor_locator(plt.MultipleLocator(step / 5))
    ax.yaxis.set_minor_locator(plt.MultipleLocator(step / 5))
    ax.grid(True, which="major", lw=0.5, alpha=0.5)
    ax.grid(True, which="minor", lw=0.25, alpha=0.25)
    ax.tick_params(labelsize=8)
    ax.set_xlabel(f"{'xyz'[u_i].upper()} (mm)")
    ax.set_ylabel(f"{'xyz'[v_i].upper()} (mm)")
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title(f"{_title(m)}  section {axis}={val}  (grid {step:g} mm, minor {step / 5:g} mm)", fontsize=10,
                 loc="left")
    fig.tight_layout()
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    info["image"] = out
    return info


def _nice_step(x: float) -> float:
    if x <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(x))
    for f in (1, 2, 5, 10):
        if x <= f * e:
            return f * e
    return 10 * e
