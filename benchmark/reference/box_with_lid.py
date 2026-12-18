from build123d import *
import agentcad as ac

ac.printer("bambu-p1s", material="petg")
IN = (60.0, 40.0, 20.0)
W, FLOOR, GAP, SKIRT = 2.0, 2.0, 0.2, 8.0
OX, OY, H = IN[0] + 2 * W, IN[1] + 2 * W, IN[2] + FLOOR
box = Box(OX, OY, H, align=(Align.CENTER, Align.CENTER, Align.MIN))
box -= Pos(0, 0, FLOOR) * Box(*IN, align=(Align.CENTER, Align.CENTER, Align.MIN))
LX, LY = OX + 2 * GAP + 2 * W, OY + 2 * GAP + 2 * W
lid = Pos(0, 0, H) * Box(LX, LY, W, align=(Align.CENTER, Align.CENTER, Align.MIN))
lid += Pos(0, 0, H - SKIRT) * (Box(LX, LY, SKIRT, align=(Align.CENTER, Align.CENTER, Align.MIN))
                               - Box(OX + 2 * GAP, OY + 2 * GAP, SKIRT, align=(Align.CENTER, Align.CENTER, Align.MIN)))
ac.part("box", box)
ac.part("lid", lid, print_rot=(180, 0, 0))
