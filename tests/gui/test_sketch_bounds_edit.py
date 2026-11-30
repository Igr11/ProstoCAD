"""The 0.18 sketch's editing tools at their edges, clicked as a person clicks (the user, 2026-11-29: every button, every
case): Trim of a line that crosses nothing, of a sized line, of a rectangle's side between two lines; Extend of a line
that points at nothing; a Fillet bigger than the sides, a Chamfer on a straight run; Offset of a rectangle inward by
more than half of it; Mirror over a line touching the figure; a corner point deleted; after each the relations met,
nothing of no size, Undo takes it back whole; Finish and the sketch opened again the same."""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
from sk_walk import *  # noqa: E402,F401,F403


def line(a, b):
    run("sketch.line_single", 300)
    click(*a)
    click(*b)
    done()
    return len(lay().lines) - 1


def rect(a, b):
    run("sketch.rectangle", 300)
    click(*a)
    click(*b)
    done()


def tool(cmd, clicks, what, before_keys=(), enter=False, undo=True):
    was, xy = state(), coords()
    run(cmd, 500)
    for f in before_keys:
        f()
    for x, y in clicks:
        click(x, y)
    if enter:
        key(Q.Key_Return)
    done()
    ok(what)
    changed = (state(), coords()) != (was, xy)
    trace(what, ":", "changed" if changed else "nothing changed", "|", ST.get("last_prompt"))
    if changed and undo:
        undo_redo_whole(was, what)
    return changed


def test_0_a_sketch():
    start()


def test_1_trim_a_line_crossing_nothing():
    i = line((10, 10), (40, 10))
    n = len(lay().lines)
    tool("sketch.trim", [(25, 10)], "Trim of a lone line")
    trace("lines", n, "->", len(lay().lines))


def test_2_trim_a_sized_line():
    v = lay()
    i = line((10, 25), (40, 25))
    run("sketch.dimension", 300)
    click(25, 25)
    click(25, 31)
    typed("30")
    done()
    j = line((20, 20), (20, 30))
    tool("sketch.trim", [(35, 25)], "Trim of a sized line's piece")
    trace("dims left", [(t["kind"], t["pts"], t.get("ref")) for t in v.ties if t["kind"].startswith("dim")])


def test_3_trim_a_rectangle_side_between_two_lines():
    rect((60, 10), (100, 35))
    line((70, 5), (70, 40))
    line((90, 5), (90, 40))
    tool("sketch.trim", [(80, 10)], "Trim of a rectangle's side between two lines")
    pull_each([(100, 35), (60, 35)], "rectangle with a side trimmed")


def test_4_extend_towards_nothing():
    line((120, 10), (130, 10))
    tool("sketch.extend", [(128, 10)], "Extend of a line pointing at nothing")


def test_5_fillet_bigger_than_the_sides():
    rect((10, 50), (20, 58))
    v = lay()
    tool("sketch.fillet", [(20, 58)], "a Fillet of 20 on a 10 x 8 rectangle",
         before_keys=[lambda: v.corner_set(dict(radius=20.0))], enter=True)
    v.corner_size = dict(v.corner_size, radius=2.0)


def test_6_fillet_two_corners_meeting():
    rect((40, 50), (50, 58))
    v = lay()
    tool("sketch.fillet", [(50, 58), (50, 50)], "Fillets of 4 on both ends of an 8 mm side",
         before_keys=[lambda: v.corner_set(dict(radius=4.0))], enter=True)
    v.corner_size = dict(v.corner_size, radius=2.0)


def test_7_chamfer_on_a_straight_run():
    run("sketch.line", 300)
    for p in ((70, 50), (80, 50), (90, 50)):
        click(*p)
    done()
    tool("sketch.chamfer", [(80, 50)], "a Chamfer where two lines run straight on", enter=True)


def test_8_offset_inward_too_far():
    rect((110, 50), (130, 60))
    tool("sketch.offset", [(120, 50), (120, 56)], "Offset of a 20 x 10 rectangle 6 inward")
    tool("sketch.offset", [(120, 50), (120, 53)], "Offset of a 20 x 10 rectangle 3 inward")


def test_9_mirror_over_a_line_touching_it():
    rect((10, 80), (25, 95))
    v = lay()
    m = line((25, 75), (25, 100))
    tool("sketch.mirror", [(10, 87), (17, 80), (17, 95), (10, 80)], "Mirror over a line on its side",
         before_keys=[], enter=True)


def test_10_a_corner_point_deleted():
    rect((60, 80), (80, 95))
    v = lay()
    was = state()
    click(80, 95)
    run("edit.delete", 400)
    ok("a rectangle's corner deleted")
    trace("deleted corner:", was, "->", state())


def test_11_finish_and_open_again():
    finish_and_reopen()
    run("sketch.cancel", 1500)


def test_99_cleanup():
    cleanup()


harness.run([test_0_a_sketch, test_1_trim_a_line_crossing_nothing, test_2_trim_a_sized_line,
             test_3_trim_a_rectangle_side_between_two_lines, test_4_extend_towards_nothing,
             test_5_fillet_bigger_than_the_sides, test_6_fillet_two_corners_meeting, test_7_chamfer_on_a_straight_run,
             test_8_offset_inward_too_far, test_9_mirror_over_a_line_touching_it, test_10_a_corner_point_deleted,
             test_11_finish_and_open_again, test_99_cleanup])
