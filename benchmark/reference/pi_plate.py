from build123d import *
import agentcad as ac
from agentcad import lib

ac.printer("bambu-x1", material="pla")
T, H = 3, 6
p = Box(70, 60, T, align=(Align.CENTER, Align.CENTER, Align.MIN))
boss = lib.insert_boss_d("M2.5")
for x in (-29, 29):
    for y in (-24.5, 24.5):
        p += Pos(x, y, T) * Cylinder(boss / 2, H, align=(Align.CENTER, Align.CENTER, Align.MIN))
        p -= Pos(x, y, T + H) * lib.insert_hole("M2.5")
ac.part("plate", p)
