"""Electronics enclosure: box with four M3 heat-set insert posts and a lid that sits on a lip.

Two printed parts shown assembled. The lid is checked for a slip-fit gap against the box.

Run:  agentcad check examples/enclosure.py
      agentcad render examples/enclosure.py --section x=0
"""

from build123d import *

import agentcad as ac
from agentcad import lib, require

ac.printer("prusa-mk4", material="pla")

# ---------------------------------------------------------------- parameters
INNER = (70.0, 50.0, 25.0)  # usable inside space, x y z
WALL = 2.0
FLOOR = 2.0
CORNER_R = 3.0
LID_T = 2.0
LIP_H = 3.0  # how far the lid's lip drops inside the box
GAP = ac.fit("slip")  # per-side clearance between lid lip and box wall
POST_INSET = 7.0  # post centre distance from inner walls (keeps the lid lip clear of the posts)
POST_D = lib.insert_boss_d("M3")

OUT_X, OUT_Y = INNER[0] + 2 * WALL, INNER[1] + 2 * WALL
BOX_H = FLOOR + INNER[2]
post_xy = [(sx * (INNER[0] / 2 - POST_INSET), sy * (INNER[1] / 2 - POST_INSET)) for sx in (-1, 1) for sy in (-1, 1)]

# ---------------------------------------------------------------- requirements
require.min_wall("box", 1.6)
require.min_wall("lid", 1.6)
require.max_overhang("box")
require.max_overhang("lid")
require.no_overlap("box", "lid")
# the lid rests on the box rim, so only measure the gap around the lip (below the rim)
require.clearance("lid", "box", GAP, tol=0.03, within=((None, None, BOX_H - LIP_H), (None, None, BOX_H - 0.01)))
require.size("box", x=OUT_X, y=OUT_Y, z=BOX_H)
require.hole("box", lib.insert("M3").hole_d, count=4, axis="z")
m3 = lib.clearance_d("M3")
for i, (x, y) in enumerate(post_xy):
    require.hole("lid", m3, at=(x, y), axis="z")
require.distance("box.post_0", "box.post_3", ((INNER[0] - 2 * POST_INSET) ** 2 + (INNER[1] - 2 * POST_INSET) ** 2) ** 0.5)

# ---------------------------------------------------------------- box
outer = extrude(RectangleRounded(OUT_X, OUT_Y, CORNER_R), BOX_H)
cavity = Pos(0, 0, FLOOR) * extrude(RectangleRounded(INNER[0], INNER[1], CORNER_R - WALL / 2), INNER[2])
box = outer - cavity

post_h = INNER[2] - LIP_H - 0.5  # stop below the lid lip
for i, (x, y) in enumerate(post_xy):
    post = Pos(x, y, FLOOR) * Cylinder(POST_D / 2, post_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
    box += post
    top = FLOOR + post_h
    box -= Pos(x, y, top) * lib.insert_hole("M3")
    ac.feature(f"box.post_{i}", at=(x, y, top), axis="z", diameter=lib.insert("M3").hole_d)

ac.part("box", box)

# ---------------------------------------------------------------- lid (shown in place, printed upside down)
plate = Pos(0, 0, BOX_H) * extrude(RectangleRounded(OUT_X, OUT_Y, CORNER_R), LID_T)
lip_outer = RectangleRounded(INNER[0] - 2 * GAP, INNER[1] - 2 * GAP, CORNER_R - WALL / 2 - GAP)
lip_inner = RectangleRounded(INNER[0] - 2 * GAP - 2 * 1.6, INNER[1] - 2 * GAP - 2 * 1.6, 1.0)
lip = Pos(0, 0, BOX_H - LIP_H) * extrude(lip_outer - lip_inner, LIP_H)
lid = plate + lip
for x, y in post_xy:
    # notch the lip around each post so it clears the post with the same gap
    lid -= Pos(x, y, BOX_H) * Cylinder(POST_D / 2 + GAP, LIP_H + 0.01, align=(Align.CENTER, Align.CENTER, Align.MAX))
    lid -= Pos(x, y, BOX_H + LID_T) * lib.clearance_hole("M3", depth=LID_T + 0.01)

ac.part("lid", lid, print_rot=(180, 0, 0))  # printed upside down: flat top on the bed
