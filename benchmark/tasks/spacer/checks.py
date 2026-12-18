from agentcad import require

require.size("spacer", x=7, y=7, z=10, tol=0.05)
require.hole("spacer", 3.4, at=(0, 0), axis="z", tol=0.3)  # any reasonable M3 clearance (3.1-3.7)
require.min_wall("spacer", 1.2)
require.max_overhang("spacer")
