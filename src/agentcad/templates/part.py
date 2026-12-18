"""{{name}}: <one line: what this part does and what it attaches to>.

Workflow: write requirements first, then geometry, then run
    agentcad check {{name}}.py
until every check passes. Then look at
    agentcad render {{name}}.py --section z=<height>
Units: mm. Z is up. The bed is under the part's lowest point.
"""

from build123d import *

import agentcad as ac
from agentcad import lib, require

ac.printer("generic", material="pla")  # e.g. "bambu-x1", "prusa-mk4"; `agentcad info printers`

# ---------------------------------------------------------------- parameters
# Every dimension that matters gets a name here. No magic numbers below.
SIZE = (40.0, 30.0, 6.0)
HOLE_SPACING = 30.0
SCREW = "M3"

# ---------------------------------------------------------------- requirements (write these first)
# Rename the part (and add more ac.part calls) to match your design.
require.size("{{name}}", x=SIZE[0], y=SIZE[1], z=SIZE[2])
require.min_wall("{{name}}")  # default: printer profile minimum
require.max_overhang("{{name}}")  # default: material limit
hole_d = lib.clearance_d(SCREW)  # the diameter clearance_hole really cuts (includes hole_comp)
require.hole("{{name}}", hole_d, count=2, axis="z")
require.distance("{{name}}.hole_a", "{{name}}.hole_b", HOLE_SPACING)

# ---------------------------------------------------------------- geometry
plate = Box(*SIZE, align=(Align.CENTER, Align.CENTER, Align.MIN))
plate = fillet(plate.edges().filter_by(Axis.Z), radius=3)

for name, x in (("hole_a", -HOLE_SPACING / 2), ("hole_b", HOLE_SPACING / 2)):
    plate -= Pos(x, 0, SIZE[2]) * lib.clearance_hole(SCREW, depth=SIZE[2])
    ac.feature(f"{{name}}.{name}", at=(x, 0, SIZE[2]), axis="z", diameter=hole_d)

ac.part("{{name}}", plate)
