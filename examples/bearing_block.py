"""Pillow block for a 608 bearing (8 mm shaft), bolted down with two M5 screws and captive nuts.

The bearing and shaft axis are horizontal (along y), 20 mm above the mounting surface.
The part prints on its side (bearing axis vertical) so the bearing pocket is round and needs no support.
"""

from build123d import *

import agentcad as ac
from agentcad import lib, require

ac.printer("bambu-p1s", material="petg")

# ---------------------------------------------------------------- parameters
BEARING = lib.bearing("608")
AXIS_H = 20.0  # shaft centre height above the mounting surface
BLOCK_W = 64.0  # along x
BLOCK_D = BEARING.width + 6.0  # along y: bearing width + 6 mm shoulder (room for an M5 nut + 2 mm walls)
BASE_T = 8.0
BOLT_SPACING = 50.0
POCKET_D = BEARING.od + 2 * ac.fit("press")
SHAFT_HOLE_D = BEARING.bore + 2.0  # shaft passes through without touching the block

# ---------------------------------------------------------------- requirements
require.min_wall("block", 2.0)
require.max_overhang("block")
require.size("block", x=BLOCK_W, y=BLOCK_D, max=(None, None, AXIS_H + POCKET_D / 2 + 6))
require.hole("block", POCKET_D, at=(0, 0, AXIS_H), axis="y", tol=0.01)
require.hole("block", SHAFT_HOLE_D, at=(0, 0, AXIS_H), axis="y")
m5 = lib.clearance_d("M5")
PRINT_ROT = (-90, 0, 0)  # printed on its back face (the shaft shoulder), bearing pocket opening upward
require.hole("block", m5, count=2, axis="z")
require.distance("block.bolt_l", "block.bolt_r", BOLT_SPACING)
require.min_bed_contact("block", 400)

# ---------------------------------------------------------------- geometry (modelled in mounted position)
ring_r = POCKET_D / 2 + 5.0
profile = (
    Pos(0, AXIS_H) * Circle(ring_r)
    + Pos(0, AXIS_H / 2) * Rectangle(2 * ring_r, AXIS_H)
    + Pos(0, BASE_T / 2) * Rectangle(BLOCK_W, BASE_T)
)
# 45 degree ramps between base and tower. Polygons must be counter-clockwise: a clockwise
# polygon is a face pointing -z and extrudes the wrong way, so mirror the right-hand one.
ramp = Polygon((ring_r, BASE_T), (ring_r + 4, BASE_T), (ring_r, BASE_T + 4), align=None)
profile += ramp + mirror(ramp, about=Plane.YZ)

block = extrude(Plane.XZ * profile, BLOCK_D / 2, both=True)  # centred on y = 0

# bearing pocket from the front face (y = -BLOCK_D/2), shaft hole through the shoulder
pocket = Rot(90, 0, 0) * lib.bearing_pocket("608", fit="press", through=BLOCK_D - BEARING.width + 0.01,
                                            shaft_clearance=1.0)
block -= Pos(0, -BLOCK_D / 2, AXIS_H) * pocket

# M5 bolts with captive nuts from below. The part prints on its back, so these holes are
# horizontal while printing: teardrops whose tip faces print-up, and hex traps
# with a flat facing print-up (a short ~4.7 mm bridge; a corner-up hex would be a 60 degree overhang).
for name, x in (("bolt_l", -BOLT_SPACING / 2), ("bolt_r", BOLT_SPACING / 2)):
    block -= Pos(x, 0, 0) * lib.teardrop_hole(lib.screw("M5").clearance["normal"], BASE_T, axis="z",
                                              point=ac.print_up(PRINT_ROT))
    block -= Pos(x, 0, 0) * Rot(180, 0, 0) * lib.nut_trap("M5")
    ac.feature(f"block.{name}", at=(x, 0, BASE_T), axis="z", diameter=m5)

ac.feature("block.bearing", at=(0, 0, AXIS_H), axis="y", diameter=POCKET_D)

ac.part("block", block, print_rot=PRINT_ROT)
