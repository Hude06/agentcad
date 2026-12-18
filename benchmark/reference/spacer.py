from build123d import *
import agentcad as ac
from agentcad import lib

s = Cylinder(3.5, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
s -= Pos(0, 0, 10) * lib.clearance_hole("M3", depth=10, comp=0)
ac.part("spacer", s)
