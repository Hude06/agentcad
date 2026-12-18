from agentcad import require

require.size("plate", x=60, y=60, z=5, tol=0.05)
for x in (-15.5, 15.5):
    for y in (-15.5, 15.5):
        require.hole("plate", 3.45, at=(x, y), axis="z", tol=0.3)
require.that("pilot hole clears 22 mm boss", lambda m: _pilot_ok(m))
for x in (-25, 25):
    require.hole("plate", 4.6, at=(x, -24), axis="z", tol=0.35)
require.min_wall("plate", 1.2)
require.max_overhang("plate")


def _pilot_ok(m):
    from agentcad import analysis as A

    hs = A.holes(m.parts["plate"].shape)
    centre = [h for h in hs if abs(h["center"][0]) < 0.05 and abs(h["center"][1]) < 0.05]
    d = max((h["diameter"] for h in centre), default=0)
    return 22.1 <= d <= 24.0, d
