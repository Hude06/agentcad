"""L-bracket: screws to a wall with two M4 screws, holds a shelf with two M3 heat-set inserts.

Run:  agentcad check examples/bracket.py
"""

from build123d import *

import agentcad as ac
from agentcad import lib, require

ac.printer("bambu-x1", material="petg")

# ---------------------------------------------------------------- parameters
WIDTH = 40.0  # along x
BASE_DEPTH = 35.0  # horizontal leg, along +y
WALL_HEIGHT = 40.0  # vertical leg, along +z
THICK = 5.0  # vertical leg
BASE_T = 8.0  # horizontal leg: deep enough for a 5.7 mm insert plus a floor
GUSSET = 3.0
WALL_HOLE_Z = 25.0  # height of the M4 wall screws
HOLE_SPACING = 24.0  # x spacing for both hole pairs
INSERT_Y = 22.0  # y position of the shelf inserts

# ---------------------------------------------------------------- requirements (written first)
require.min_wall("bracket", 1.2)
require.max_overhang("bracket")
require.size("bracket", x=WIDTH, y=BASE_DEPTH, z=WALL_HEIGHT)
require.min_bed_contact("bracket", 1000)
require.distance("bracket.wall_a", "bracket.wall_b", HOLE_SPACING)
require.distance("bracket.insert_a", "bracket.insert_b", HOLE_SPACING)
m4 = lib.clearance_d("M4")
require.hole("bracket", m4, at=(-HOLE_SPACING / 2, 0, WALL_HOLE_Z), axis="y")
require.hole("bracket", lib.insert("M3").hole_d, count=2, axis="z")

# ---------------------------------------------------------------- geometry
# Printed standing as an L: base on the bed, wall vertical.
base = Box(WIDTH, BASE_DEPTH, BASE_T, align=(Align.CENTER, Align.MIN, Align.MIN))
wall = Box(WIDTH, THICK, WALL_HEIGHT, align=(Align.CENTER, Align.MIN, Align.MIN))
bracket = base + wall

# triangular gussets at both sides, 45 degrees so they print without support
for x in (-WIDTH / 2, WIDTH / 2 - GUSSET):
    tri = Polygon((THICK, BASE_T), (THICK + 20, BASE_T), (THICK, BASE_T + 20), align=None)
    gusset = extrude(Plane.YZ.offset(x) * tri, GUSSET)
    bracket += gusset

# wall screw holes: horizontal (along y), so use teardrops pointing up
for i, x in enumerate((-HOLE_SPACING / 2, HOLE_SPACING / 2)):
    bracket -= Pos(x, -1, WALL_HOLE_Z) * lib.teardrop_hole(lib.screw("M4").clearance["normal"], THICK + 2)
    ac.feature(f"bracket.wall_{'ab'[i]}", at=(x, 0, WALL_HOLE_Z), axis="y", diameter=m4)

# heat-set inserts in the base, from the top
for i, x in enumerate((-HOLE_SPACING / 2, HOLE_SPACING / 2)):
    bracket -= Pos(x, INSERT_Y, BASE_T) * lib.insert_hole("M3")
    ac.feature(f"bracket.insert_{'ab'[i]}", at=(x, INSERT_Y, BASE_T), axis="z", diameter=lib.insert("M3").hole_d)

ac.part("bracket", bracket)
