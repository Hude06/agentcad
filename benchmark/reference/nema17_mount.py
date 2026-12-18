from build123d import *
import agentcad as ac
from agentcad import lib

ac.printer("prusa-mk4", material="petg")
T = 5
p = Box(60, 60, T, align=(Align.CENTER, Align.CENTER, Align.MIN))
p = fillet(p.edges().filter_by(Axis.Z), 4)
p -= Pos(0, 0, T) * lib.hole(22.5, T, comp=0)
for x in (-15.5, 15.5):
    for y in (-15.5, 15.5):
        p -= Pos(x, y, T) * lib.clearance_hole("M3", depth=T, comp=0)
for x in (-25, 25):
    p -= Pos(x, -24, T) * lib.clearance_hole("M4", depth=T, comp=0)
ac.part("plate", p)
