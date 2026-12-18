"""Checks must catch real problems and pass good geometry."""

import os
import subprocess
import sys
import textwrap

import pytest
from build123d import Align, Box, Cylinder, Pos, Rot, fillet, Axis

import agentcad as ac
from agentcad import analysis as A, lib, registry, require
from agentcad.runner import run_checks

ROOT = os.path.dirname(os.path.dirname(__file__))
ON_BED = (Align.CENTER, Align.CENTER, Align.MIN)


@pytest.fixture(autouse=True)
def fresh():
    registry.reset()
    yield


def results(kind=None):
    rs = run_checks(registry.current())
    return [r for r in rs if kind is None or r["kind"] == kind]


def one(kind):
    rs = results(kind)
    assert len(rs) == 1, rs
    return rs[0]


# ---------------------------------------------------------------- walls

def test_min_wall_finds_thin_wall():
    cup = Box(20, 20, 10, align=ON_BED) - Pos(0, 0, 1) * Box(19, 19, 10, align=ON_BED)  # 0.5 mm side walls
    ac.part("cup", cup)
    require.min_wall("cup", 1.2)
    r = one("min_wall")
    assert r["status"] == "fail"
    assert 0.45 <= r["measured"] <= 0.55


def test_min_wall_passes_thick_part():
    ac.part("block", Box(20, 20, 10, align=ON_BED))
    require.min_wall("block", 1.2)
    r = one("min_wall")
    assert r["status"] == "pass" and r["measured"] == pytest.approx(10, abs=0.01)


# ---------------------------------------------------------------- overhangs

def test_overhang_flags_long_ceiling_and_passes_short_bridge():
    # table: two legs and a top. 40 mm span is too long to bridge.
    table = Box(50, 10, 20, align=ON_BED) - Pos(0, 0, -1) * Box(40, 12, 16, align=ON_BED)
    ac.part("table", table)
    require.max_overhang("table", max_bridge=10)
    r = one("max_overhang")
    assert r["status"] == "fail"
    assert r["regions"][0]["kind"] == "long_bridge"
    assert r["regions"][0]["span_mm"] == pytest.approx(40, abs=0.5)


def test_short_bridge_passes():
    arch = Box(16, 10, 20, align=ON_BED) - Pos(0, 0, -1) * Box(6, 12, 16, align=ON_BED)
    ac.part("arch", arch)
    require.max_overhang("arch", max_bridge=10)
    r = one("max_overhang")
    assert r["status"] == "pass"
    assert r["bridges"]


def test_round_horizontal_hole_fails_teardrop_passes():
    ac.printer(material="petg")
    blk = Box(20, 10, 20, align=ON_BED)
    ac.part("round", blk - Pos(0, -6, 10) * Rot(-90, 0, 0) * Cylinder(4, 12, align=ON_BED))
    ac.part("tear", Pos(40, 0, 0) * (blk - Pos(0, -6, 10) * lib.teardrop_hole(8, 12)))
    require.max_overhang("round")
    require.max_overhang("tear")
    rs = results("max_overhang")
    assert [r["status"] for r in rs] == ["fail", "pass"]


def test_print_rot_changes_overhang_result():
    # an upside-down cup has a ceiling; flipped for printing it is fine
    cup = Box(30, 30, 10, align=ON_BED) - Box(26, 26, 8, align=(Align.CENTER, Align.CENTER, Align.MIN))
    ac.part("lid_as_modelled", cup)
    ac.part("lid_flipped", Pos(50, 0, 0) * cup, print_rot=(180, 0, 0))
    require.max_overhang("lid_as_modelled")
    require.max_overhang("lid_flipped")
    assert [r["status"] for r in results("max_overhang")] == ["fail", "pass"]


def test_print_to_model_mapping_roundtrip():
    ac.part("p", Pos(10, 20, 30) * Box(10, 4, 2, align=ON_BED), print_rot=(-90, 0, 0))
    rec = registry.current().parts["p"]
    ps = rec.print_shape
    bb = ps.bounding_box()
    assert bb.min.Z == pytest.approx(0, abs=1e-9)
    # the print-pose centre maps back to the model-pose centre
    pc = [(bb.min.X + bb.max.X) / 2, (bb.min.Y + bb.max.Y) / 2, (bb.min.Z + bb.max.Z) / 2]
    assert rec.to_model(pc) == pytest.approx([10, 20, 31], abs=1e-6)


# ---------------------------------------------------------------- holes

def test_holes_ignores_concave_fillets():
    tray = Box(40, 40, 10, align=ON_BED) - Pos(0, 0, 2) * fillet(
        Box(30, 30, 10, align=ON_BED).edges().filter_by(Axis.Z), radius=3)
    tray -= Pos(0, 0, 2) * Cylinder(3, 2.01, align=(Align.CENTER, Align.CENTER, Align.MAX))
    hs = A.holes(tray)
    assert [h["diameter"] for h in hs] == [6.0]


def test_hole_at_position():
    plate = Box(40, 20, 4, align=ON_BED) - Pos(10, 5, 4) * lib.hole(3.0, 4, comp=0)
    ac.part("plate", plate)
    require.hole("plate", 3.0, at=(10, 5), axis="z")
    require.hole("plate", 3.0, at=(10, 6), axis="z")
    assert [r["status"] for r in results("hole")] == ["pass", "fail"]


def test_feature_must_exist_in_geometry():
    plate = Box(40, 20, 4, align=ON_BED) - Pos(10, 0, 4) * lib.hole(3.0, 4, comp=0)
    ac.part("plate", plate)
    ac.feature("plate.good", at=(10, 0, 4), axis="z", diameter=3.0)
    ac.feature("plate.wrong", at=(-10, 0, 4), axis="z", diameter=3.0)
    assert [r["status"] for r in results("feature")] == ["pass", "fail"]


# ---------------------------------------------------------------- assemblies

def test_clearance_and_overlap():
    ac.part("a", Box(10, 10, 10, align=ON_BED))
    ac.part("b", Pos(10.2, 0, 0) * Box(10, 10, 10, align=ON_BED))
    ac.part("c", Pos(-9, 0, 0) * Box(10, 10, 10, align=ON_BED))
    require.clearance("a", "b", 0.2, tol=0.01)
    require.no_overlap("a", "b")
    require.no_overlap("a", "c")
    rc = one("clearance")
    assert rc["status"] == "pass" and rc["measured"] == pytest.approx(0.2, abs=1e-6)
    assert [r["status"] for r in results("no_overlap")] == ["pass", "fail"]


def test_clearance_within_region():
    base = Box(20, 20, 10, align=ON_BED) - Pos(0, 0, 2) * Box(16, 16, 10, align=ON_BED)
    plug = Pos(0, 0, 10) * Box(20, 20, 2, align=ON_BED) + Pos(0, 0, 7) * Box(15.6, 15.6, 3, align=ON_BED)
    ac.part("base", base)
    ac.part("plug", plug)
    require.clearance("plug", "base", 0.2, tol=0.01)  # whole parts touch at the rim
    require.clearance("plug", "base", 0.2, tol=0.01, within=((None, None, 7), (None, None, 9.99)))
    assert [r["status"] for r in results("clearance")] == ["fail", "pass"]


def test_bed_fit_uses_printer():
    ac.printer("bambu-a1-mini")
    ac.part("big", Box(200, 20, 5, align=ON_BED))
    r = [x for x in results("fits_bed")][0]
    assert r["status"] == "fail"


def test_distance_between_parallel_axes():
    ac.part("p", Box(50, 10, 5, align=ON_BED))
    ac.feature("p.a", at=(-12, 0, 5), axis="z")
    ac.feature("p.b", at=(12, 0, 0), axis="z")
    require.distance("p.a", "p.b", 24)
    assert one("distance")["status"] == "pass"


# ---------------------------------------------------------------- library

def test_nut_trap_size():
    trap = lib.nut_trap("M3", depth=3)
    bb = trap.bounding_box()
    assert bb.size.Y == pytest.approx(5.5 + 2 * ac.fit("snug"), abs=1e-6)  # across flats along y
    assert bb.max.Z == pytest.approx(0) and bb.min.Z == pytest.approx(-3)


def test_clearance_hole_includes_comp():
    h = lib.clearance_hole("M3", 5)
    assert h.bounding_box().size.X == pytest.approx(3.4 + ac.profile().hole_comp, abs=1e-6)


# ---------------------------------------------------------------- CLI + examples

def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "agentcad.cli", *args], capture_output=True, text=True, cwd=ROOT)


@pytest.mark.parametrize("example", ["bracket", "enclosure", "bearing_block"])
def test_examples_pass(example):
    p = run_cli("check", f"examples/{example}.py", "-q")
    assert p.returncode == 0, p.stdout + p.stderr


def test_cli_model_error_points_at_line(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(textwrap.dedent("""
        from build123d import *
        import agentcad as ac
        b = Box(10, 10, 2)
        b = fillet(b.edges().filter_by(Axis.Z), radius=6)
        ac.part("b", b)
    """))
    p = run_cli("check", str(f))
    assert p.returncode == 2
    assert "bad.py:5" in p.stdout and "hint" in p.stdout


def test_cli_fail_exit_code(tmp_path):
    f = tmp_path / "thin.py"
    f.write_text(textwrap.dedent("""
        from build123d import *
        import agentcad as ac
        from agentcad import require
        require.min_wall("p", 2)
        ac.part("p", Box(10, 10, 1))
    """))
    p = run_cli("check", str(f), "--json")
    assert p.returncode == 1
    assert '"fail": 1' in p.stdout


@pytest.mark.parametrize("task", ["spacer", "nema17_mount", "pi_plate", "box_with_lid", "rod_hook"])
def test_benchmark_references_pass(task):
    p = run_cli("check", f"benchmark/reference/{task}.py", "--with", f"benchmark/tasks/{task}/checks.py",
                "--no-own", "-q")
    assert p.returncode == 0, p.stdout + p.stderr


# ---------------------------------------------------------------- regressions from the blind agent test

def test_countersink_is_widest_at_surface():
    from build123d import Plane, section

    cut = lib.clearance_hole("M4", 6, head="countersunk")
    def width_at(z):
        return section(cut, Plane.XY.offset(z)).bounding_box().size.X
    assert width_at(-0.01) > width_at(-1.0) > width_at(-3.0)
    assert width_at(-0.01) == pytest.approx(lib.screw("M4").csk_head_d + 0.2 + ac.profile().hole_comp, abs=0.05)


def test_print_up():
    assert ac.print_up() == (0.0, 0.0, 1.0)
    assert ac.print_up((180, 0, 0)) == pytest.approx((0, 0, -1))
    assert ac.print_up((-90, 0, 0)) == pytest.approx((0, -1, 0))


def test_teardrop_aimed_with_print_up_prints_clean():
    rot = (0, 90, 0)
    blk = Box(20, 20, 20, align=ON_BED)
    hole = Pos(0, -11, 10) * lib.teardrop_hole(5, 22, axis="y", point=ac.print_up(rot))
    ac.part("good", blk - hole, print_rot=rot)
    ac.part("bad", Pos(40, 0, 0) * (blk - Pos(0, -11, 10) * lib.teardrop_hole(5, 22)), print_rot=rot)
    require.max_overhang("good")
    require.max_overhang("bad")
    assert [r["status"] for r in results("max_overhang")] == ["pass", "fail"]


def test_keep_out():
    cup = Box(20, 20, 10, align=ON_BED) - Pos(0, 0, 2) * Box(16, 16, 10, align=ON_BED)
    ac.part("cup", cup)
    require.keep_out("cup", ((-8, -8, 2.01), (8, 8, 10)))
    require.keep_out("cup", ((-8.5, -8, 2.01), (8, 8, 10)))
    assert [r["status"] for r in results("keep_out")] == ["pass", "fail"]


def test_clearance_d_matches_cut():
    plate = Box(20, 20, 4, align=ON_BED) - Pos(0, 0, 4) * lib.clearance_hole("M3", 4)
    ac.part("p", plate)
    require.hole("p", lib.clearance_d("M3"), at=(0, 0), axis="z", tol=0.001)
    assert one("hole")["status"] == "pass"


# ---------------------------------------------------------------- regressions from the 2026-12-18 blind test

def test_min_wall_catches_tapering_rib_but_not_ordinary_corners():
    from build123d import Plane, Polygon, extrude

    rib = extrude(Plane.YZ.offset(-10) * Polygon((-1.5, 0), (1.5, 0), (0, 10), align=None), 20)
    ac.part("rib", Box(20, 20, 5, align=(Align.CENTER, Align.CENTER, Align.MAX)) + rib)
    # 75 degree corner: sharp, but not a thin wall
    ac.part("slope", extrude(Plane.YZ * Polygon((0, 0), (40, 0), (30, 37), (0, 37), align=None), 20))
    require.min_wall("rib", 0.8)
    require.min_wall("slope", 3)
    by = {r["check"]: r for r in results("min_wall")}
    assert by["rib: min wall"]["status"] == "fail"
    assert by["slope: min wall"]["status"] == "pass", by["slope: min wall"]


def test_clearance_zero_inside_range_passes_and_contact():
    ac.part("base", Box(20, 20, 2, align=ON_BED))
    ac.part("block", Pos(0, 0, 2) * Box(10, 10, 10, align=ON_BED), printed=False)
    ac.part("far", Pos(0, 0, 3) * Box(10, 10, 10, align=ON_BED), printed=False)
    require.clearance("base", "block", min=0.0, max=0.2)
    require.contact("block", "base")
    require.contact("far", "base")
    assert one("clearance")["status"] == "pass"
    c = {r["check"]: r for r in results("contact")}
    assert c["block rests on base"]["status"] == "pass"
    assert c["far rests on base"]["status"] == "fail" and c["far rests on base"]["measured"] == pytest.approx(1)


def _slot_and_slider(thickness):
    """Slot 2 mm tall, slider centred 0.2 mm above its floor: 2.0 - 0.2 - thickness play on top."""
    slot = Box(30, 20, 6, align=ON_BED) - Pos(0, 0, 2) * Box(32, 10, 2, align=ON_BED)
    ac.part("slot", slot)
    ac.part("slider", Pos(0, 0, 2.2) * Box(30, 9.6, thickness, align=ON_BED))
    require.gap("slider", "slot", min=0.15, max=0.25)


def test_gap_passes_even_fit():
    _slot_and_slider(1.6)
    r = one("gap")
    assert r["status"] == "pass", r
    assert r["measured"][0] == pytest.approx(0.2, abs=0.01) and r["measured"][1] == pytest.approx(0.2, abs=0.01)


def test_gap_fails_loose_fit_that_clearance_passes():
    _slot_and_slider(1.0)  # 0.8 mm of play on top
    require.clearance("slider", "slot", min=0.15, max=0.25)
    assert one("clearance")["status"] == "pass"  # the closest spot looks fine...
    r = one("gap")
    assert r["status"] == "fail" and r["measured"][1] == pytest.approx(0.8, abs=0.02)  # ...gap does not


def test_group_keeps_assembly_positions():
    from agentcad.inspection import plate_layout

    ring = Cylinder(6, 4, align=ON_BED) - Cylinder(4, 4, align=ON_BED)
    pin = Pos(0, 0, -1) * Cylinder(3.5, 6, align=ON_BED)
    ac.part("ring", ring, group="link")
    ac.part("pin", pin, group="link")
    m = registry.current()
    rb, pb = m.parts["ring"].print_shape.bounding_box(), m.parts["pin"].print_shape.bounding_box()
    assert pb.min.Z == pytest.approx(0) and rb.min.Z == pytest.approx(1)  # shifted together, not each to z=0
    assert len(m.print_units()) == 1
    assert plate_layout(m)["fits"]


def test_group_needs_same_print_rot():
    ac.part("a", Box(5, 5, 5), group="g")
    with pytest.raises(ValueError, match="same print_rot"):
        ac.part("b", Box(5, 5, 5), group="g", print_rot=(180, 0, 0))


def test_plate_overflow_warns_and_export_refuses(tmp_path):
    f = tmp_path / "two.py"
    f.write_text(textwrap.dedent("""
        from build123d import *
        import agentcad as ac
        ac.printer("bambu-a1-mini")
        ac.part("a", Box(120, 120, 10))
        ac.part("b", Box(120, 120, 10))
    """))
    p = run_cli("check", str(f))
    assert "WARN  all printed parts fit on one plate" in p.stdout
    p = run_cli("export", str(f), "-o", str(tmp_path / "out"))
    assert p.returncode == 1 and "--separate" in p.stdout
    p = run_cli("export", str(f), "-o", str(tmp_path / "out"), "--separate")
    assert p.returncode == 0, p.stdout + p.stderr


def test_bed_fail_names_part_and_suggests_spin():
    ac.printer("bambu-a1-mini")
    ac.part("plate", Box(185, 30, 4, align=ON_BED))
    r = [x for x in results("fits_bed")][0]
    assert r["status"] == "fail" and "plate is 185.0 x 30.0" in r["message"] and "turn it" in r["message"]


def test_overhang_ledge_and_small_lip():
    # shelf sticking out 3 mm from a wall at mid height fails; a 0.8 mm lip passes as small
    wall = Box(20, 5, 30, align=ON_BED)
    ac.part("shelf", wall + Pos(0, 4, 15) * Box(20, 3, 2, align=ON_BED))
    ac.part("lip", Pos(40, 0, 0) * (wall + Pos(0, 2.9, 15) * Box(20, 0.8, 2, align=ON_BED)))
    require.max_overhang("shelf")
    require.max_overhang("lip")
    by = {r["check"]: r for r in results("max_overhang")}
    assert by["shelf: overhangs"]["status"] == "fail"
    assert by["shelf: overhangs"]["regions"][0]["kind"] == "ledge"
    assert by["lip: overhangs"]["status"] == "pass"


def test_overhang_center_is_on_the_surface():
    # L-shaped ceiling: the bbox centre of the region is in mid-air, the reported point must not be
    ac.part("l", Box(30, 30, 20, align=ON_BED) - Pos(5, 5, -1) * Box(20, 20, 16, align=ON_BED))
    require.max_overhang("l", max_bridge=5)
    r = one("max_overhang")
    assert r["status"] == "fail"
    assert r["regions"][0]["center"][2] == pytest.approx(15, abs=0.01)


def test_hole_hint_for_double_compensation():
    blk = Box(20, 20, 5, align=ON_BED) - Pos(0, 0, 5) * lib.hole(lib.clearance_d("M3"), 5)
    ac.part("p", blk)
    require.hole("p", lib.clearance_d("M3"), at=(0, 0))
    assert "nominal size" in one("hole")["message"]


def test_unknown_part_suggests_name():
    ac.part("plate", Box(5, 5, 5))
    require.min_wall("plat")
    assert "did you mean 'plate'" in one("min_wall")["message"]


def test_empty_boolean_message():
    ac.part("a", Box(10, 10, 10) - Box(20, 20, 20))
    r = [x for x in results("valid")][0]
    assert r["status"] == "fail" and "empty shape" in r["message"]
    assert all(x["status"] != "error" for x in results())


def test_syntax_error_points_at_model_line(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from build123d import *\nimport agentcad as ac\na = Box(10, 10, 10\nac.part('a', a)\n")
    p = run_cli("check", str(f))
    assert p.returncode == 2 and "bad.py:3" in p.stdout and "a = Box(10, 10, 10" in p.stdout


# ---------------------------------------------------------------- motion, angles, strength, snap fits

def _flap():
    ac.part("base", Box(40, 20, 3, align=(Align.CENTER, Align.MAX, Align.MIN)))
    ac.part("flap", Pos(0, 0.5, 0) * Box(40, 20, 3, align=(Align.CENTER, Align.MIN, Align.MIN)))


def test_swing_free_and_blocked():
    _flap()
    require.swing("flap", "base", ((0, 0.25, 3), "x"), (0, 180), step=15)
    require.swing("flap", "base", ((0, 0.25, 3), "x"), (0, -30), step=10)
    by = {r["check"]: r for r in results("swing")}
    assert by["flap swings 0..180 deg past base"]["status"] == "pass"
    bad = by["flap swings 0..-30 deg past base"]
    assert bad["status"] == "fail" and "-10 deg" in bad["message"]


def test_swing_axis_from_feature():
    _flap()
    ac.feature("base.hinge", at=(0, 0.25, 3), axis="x")
    require.swing("flap", "base", "base.hinge", (0, 90))
    assert one("swing")["status"] == "pass"


def test_slide_stops_at_collision():
    ac.part("rail", Box(40, 20, 3, align=ON_BED))
    ac.part("car", Pos(0, 0, 10) * Box(10, 10, 2, align=ON_BED), printed=False)
    require.slide("car", "rail", (0, 0, -1), 10, step=1)
    r = one("slide")
    assert r["status"] == "fail" and "8 mm" in r["message"]


def test_angle_of_face():
    import math

    back = Rot(-25, 0, 0) * Box(20, 4, 60, align=(Align.CENTER, Align.MIN, Align.MIN))
    ac.part("stand", Box(20, 30, 4, align=(Align.CENTER, Align.MIN, Align.MIN)) + back)
    t = math.radians(25)
    require.angle("stand", (0, 30 * math.sin(t), 30 * math.cos(t)), 65)
    require.angle("stand", (0, 30 * math.sin(t), 30 * math.cos(t)), 60)
    r1, r2 = results("angle")
    assert r1["status"] == "pass" and r1["measured"] == pytest.approx(65, abs=0.01)
    assert r2["status"] == "fail"


def test_section_props_match_hand_calc():
    sp = ac.section_props(Box(30, 6, 60, align=ON_BED), "z=10")
    assert sp["area_mm2"] == pytest.approx(180)
    assert sp["S_min_mm3"] == pytest.approx(30 * 6**2 / 6)
    assert sp["I_max_mm4"] == pytest.approx(6 * 30**3 / 12)


def test_bending_knows_layer_direction():
    ac.printer("bambu-a1-mini", material="pla")
    leg = Box(30, 6, 60, align=ON_BED)
    ac.part("upright", leg)                          # section z=1 lies flat on the bed: across layers
    ac.part("side", Pos(50, 0, 0) * leg, print_rot=(90, 0, 0))  # printed on its side: along layers
    require.bending("upright", "z=1", force=49, lever=60)   # 5 kg at 60 mm: 16.3 MPa
    require.bending("side", "z=1", force=49, lever=60)
    by = {r["check"]: r for r in results("bending")}
    assert by["upright: bending at z=1"]["status"] == "fail"
    assert by["upright: bending at z=1"]["measured"] == pytest.approx(16.33, abs=0.01)
    assert by["side: bending at z=1"]["status"] == "pass"


def test_snap_hook_and_strain():
    h = lib.snap_hook(15, 1.6, 6, 0.8)
    assert len(h.solids()) == 1
    bb = h.bounding_box().size
    assert (bb.X, bb.Y, bb.Z) == pytest.approx((2.4, 6, 15))
    assert lib.snap_strain(15, 1.6, 0.8) == pytest.approx(1.5 * 1.6 * 0.8 / 225)
    with pytest.raises(ValueError):
        lib.snap_hook(1, 1.6, 6, 0.8)


# ---------------------------------------------------------------- printed threads

@pytest.mark.parametrize("size", ["M3", "M8", "M30"])
def test_thread_builds_one_solid(size):
    for internal in (False, True):
        t = lib.thread(size, 10, internal=internal)
        assert len(t.solids()) == 1 and t.is_valid


def test_bolt_and_nut_mesh():
    ac.printer("bambu-a1-mini")
    bolt = lib.thread("M12", 20) + Cylinder(9, 6, align=(Align.CENTER, Align.CENTER, Align.MAX))
    h = 8
    nut = Box(20, 20, h, align=ON_BED)
    nut -= Pos(0, 0, h) * lib.thread_countersink("M12")
    nut -= Rot(180, 0, 0) * lib.thread_countersink("M12")
    nut -= Pos(0, 0, h) * lib.thread("M12", h, internal=True)
    # nut thread's z=0 ends up at 8 (cutter) + 8 (nut placement) = 16 above the bolt's
    ac.part("bolt", bolt)
    ac.part("nut", Pos(0, 0, 8) * Rot(0, 0, lib.thread_turn(16, "M12")) * nut)
    require.no_overlap("bolt", "nut")
    require.gap("nut", "bolt", 0.2, 0.5, within=((None, None, 9.5), (None, None, 14.5)))
    require.max_overhang("bolt")
    require.max_overhang("nut")
    require.min_wall("nut", ignore=((-7, -7, None), (7, 7, None)))
    rs = {r["kind"] + r["check"]: r for r in results()}
    assert all(r["status"] == "pass" for r in rs.values()), [r for r in rs.values() if r["status"] != "pass"]
    gap = next(r for r in rs.values() if r["kind"] == "gap")
    # flank gap = half the total radial clearance: (0.2 + 0.2 + 0.15 / 2) / 2
    assert gap["measured"][0] == pytest.approx(0.2375, abs=0.01)


def test_thread_tooth_is_not_a_thin_wall_but_slow_taper_is():
    ac.part("rod", lib.thread("M12", 20, chamfer=False))
    require.min_wall("rod", ignore=[((None, None, None), (None, None, 2)), ((None, None, 18), (None, None, None))])
    assert one("min_wall")["status"] == "pass"
