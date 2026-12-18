from agentcad import require

require.hole("hook", 4.65, at=(0, 0, 0), axis="y", tol=0.4)
require.hole("hook", 4.65, at=(0, 0, 30), axis="y", tol=0.4)
require.min_wall("hook", 1.6)
require.max_overhang("hook")
require.that("cradle fits a 15 mm rod with 0.3-0.5 mm clearance", lambda m: _rod_ok(m))
require.that("hook does not cross the wall plane", lambda m: (m.parts["hook"].shape.bounding_box().min.Y >= -0.01,
                                                          m.parts["hook"].shape.bounding_box().min.Y))


def _rod_ok(m):
    from agentcad import analysis as A

    hs = [h for h in A.holes(m.parts["hook"].shape) if abs(abs(h["axis"][0]) - 1) < 1e-3]
    near = [h for h in hs if abs(h["center"][1] - 30) < 0.5]
    if near:
        d = near[0]["diameter"]
        return 15.6 <= d <= 16.0, d
    # U cradle: partial cylinder. Look for a concave cylinder face of the right size.
    from build123d import GeomType

    for f in m.parts["hook"].shape.faces().filter_by(GeomType.CYLINDER):
        if f.is_circular_concave and abs(f.axis_of_rotation.position.Y - 30) < 0.5 and \
                abs(abs(f.axis_of_rotation.direction.X) - 1) < 1e-3:
            d = 2 * f.radius
            return 15.6 <= d <= 16.0, round(d, 3)
    return False, "no rod cradle at y=30"
