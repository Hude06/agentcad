from build123d import *
import agentcad as ac
from agentcad import lib

ROD = 15.0
CR = ROD / 2 + 0.4       # cradle radius
WALL_T = 6.0             # back plate thickness (along y)
ARM_W = 14.0             # along x
RING = 4.0               # cradle wall
# back plate from z=-8 to z=38 against the wall
back = Pos(0, WALL_T / 2, 15) * Box(ARM_W, WALL_T, 46)
# arm from the plate out to the cradle, below the rod
arm = Pos(0, (WALL_T + 30) / 2, -8 + 3) * Box(ARM_W, 30 - WALL_T + 0.01, 6)
# cradle: ring around the rod axis (x axis at y=30, z=CR+...) with the top opened
cz = -8 + CR + RING
ring = Pos(0, 30, cz) * Rot(0, 90, 0) * Cylinder(CR + RING, ARM_W)
hook = back + arm + ring
hook -= Pos(0, 30, cz) * Rot(0, 90, 0) * Cylinder(CR, ARM_W + 1)
hook -= Pos(0, 30, cz + 50) * Box(ARM_W + 2, 2 * CR, 100)   # open the top of the cradle, full width
# cut the cradle tips flat 2 mm above the rod axis: a pointed tip would be a sliver
hook -= Pos(0, 30, cz + 2 + 50) * Box(ARM_W + 2, 2 * (CR + RING) + 2, 100)

# Prints lying on its side (model -x up). Screw holes run along y, so they are horizontal while
# printing: teardrop + 90 degree countersink, with the teardrop point facing print-up (model -x).
m4 = lib.screw("M4")
d = m4.clearance["normal"]
head = m4.csk_head_d + 0.4
h = (head - d) / 2
csk = Pos(0, WALL_T - h, 0) * Rot(-90, 0, 0) * Cone(d / 2, head / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
for z in (0, 30):
    cutter = lib.teardrop_hole(d, WALL_T + 0.01) + csk
    hook -= Pos(0, 0, z) * Rot(0, -90, 0) * cutter
ac.part("hook", hook, print_rot=(0, 90, 0))
