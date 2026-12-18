from agentcad import lib, require

require.size("plate", x=70, y=60, z=9, tol=0.05)
d = lib.insert("M2.5").hole_d
for x in (-29, 29):
    for y in (-24.5, 24.5):
        require.hole("plate", d, at=(x, y), axis="z", tol=0.15)
require.min_wall("plate", 1.0)
require.max_overhang("plate")
require.that("insert holes deep enough (>= 4 mm)", lambda m: _depth_ok(m))


def _depth_ok(m):
    from agentcad import analysis as A

    hs = [h for h in A.holes(m.parts["plate"].shape) if abs(h["diameter"] - lib.insert("M2.5").hole_d) <= 0.15]
    depths = [h["depth"] for h in hs]
    return (len(depths) >= 4 and min(depths) >= 4.0), depths
