from agentcad import require

require.size("box", min=(64, 44, None))
require.no_overlap("box", "lid")
require.min_wall("box", 1.6)
require.min_wall("lid", 1.6)
require.max_overhang("box")
require.max_overhang("lid")
require.that("inner cavity at least 60 x 40 x 20", lambda m: _cavity_ok(m))
require.that("side clearance between lid skirt and box is 0.15-0.25 mm", lambda m: _gap_ok(m))


def _cavity_ok(m):
    from build123d import Align, Box, Pos

    b = m.parts["box"].shape
    bb = b.bounding_box()
    # a 60 x 40 x 20 block (minus a hair) hanging down from the box rim must not hit the box
    probe = Pos(0, 0, bb.max.Z - 19.95) * Box(59.9, 39.9, 19.9, align=(Align.CENTER, Align.CENTER, Align.MIN))
    inter = b & probe
    return (inter is None or inter.volume < 1e-3), round(inter.volume, 3) if inter is not None else 0


def _gap_ok(m):
    # measure along +x at mid-height of the skirt overlap
    from build123d import Axis

    box, lid = m.parts["box"].shape, m.parts["lid"].shape
    bb = box.bounding_box()
    lb = lid.bounding_box()
    z = (max(bb.min.Z, lb.min.Z) + bb.max.Z) / 2
    ray = Axis((0, 0, z), (1, 0, 0))
    xb = bb.max.X  # outside of the box wall
    xl = min((p.X for p, _ in lid.find_intersection_points(ray) if p.X > 0), default=None)
    if xl is None:
        return False, "lid skirt not found on +x side"
    gap = xl - xb
    return 0.15 <= gap <= 0.25, round(gap, 4)
