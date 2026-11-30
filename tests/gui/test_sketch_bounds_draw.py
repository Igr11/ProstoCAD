"""The 0.18 sketch's drawing tools at their edges, clicked as a person clicks (the user, 2026-11-29: every button, every
case, from the first in the sketch to the last in 3D): a click on a point or a line already there, two clicks on one
spot, three points on one line, a chain closed on its start; after each, the relations met, nothing of no size, Undo
takes the step back whole, every point pulled keeps them."""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests", "gui"))
sys.path.insert(0, os.path.join(os.environ["INCAD_REPO"], "tests"))
import harness  # noqa: E402
from sk_walk import *  # noqa: E402,F401,F403


def step(cmd, clicks, what, enter=False, undos=1):
    run(cmd, 300)
    before = state()
    for x, y in clicks:
        click(x, y)
    if enter:
        key(Q.Key_Return)
    done()
    ok(what)
    if state() != before:
        undo_redo_whole(before, what, undos)
    return before


def test_0_a_sketch():
    start()


def test_1_chain_closed_on_its_start():
    b = step("sketch.line", [(0, 0), (20, 0), (20, 15), (0, 0)], "a chain closed on its start", undos=3)
    v = lay()
    new = list(range(b["lines"], len(v.lines)))
    assert len(new) == 3, "chain: %d lines" % len(new)
    ends = [k for i in new for k in v.lines[i]]
    assert len(set(ends)) == 3, "the chain does not close: %d points for 3 lines" % len(set(ends))
    pull_each([(0, 0), (20, 0), (20, 15)], "closed chain")


def test_2_line_from_an_end_already_there():
    b = step("sketch.line_single", [(20, 15), (35, 25)], "a line from the chain's corner")
    v = lay()
    corner = [k for k in range(len(v.pts)) if dist(v.pts[k], P(20, 15)) < 0.2]  # a click lands to a pixel
    joined = any(v.lines[-1][0] == k or v.lines[-1][1] == k for k in corner)
    tied = any(t["kind"] in ("con_coincident", "coincident") for t in v.ties[b["ties"]:])
    assert joined or tied, "the new line does not start at the corner (points %s)" % corner
    pull_each([(35, 25)], "line from the corner")


def test_3_line_ending_on_a_line():
    v = lay()
    step("sketch.line_single", [(10, -10), (10, 0)], "a line ending on the chain's base")
    p = v.lines[-1][1]
    a, b = v.lines[0]
    pull_each([(10, -10)], "line ending on a line")
    q = v.pts[p]
    cross = (v.pts[b].x() - v.pts[a].x()) * (q.y() - v.pts[a].y()) - (v.pts[b].y() - v.pts[a].y()) * (q.x() - v.pts[a].x())
    trace("end on base, cross", cross)


def test_4_two_clicks_on_one_spot():
    for cmd, n in (("sketch.line_single", 2), ("sketch.rectangle", 2), ("sketch.rectangle_center", 2),
                   ("sketch.circle", 2), ("sketch.slot", 3), ("sketch.polygon", 2), ("sketch.ellipse_3pt", 2),
                   ("sketch.arc_center", 3)):
        step(cmd, [(60, 10)] * n, "%s with every click on one spot" % cmd)


def test_5_rectangle_of_no_width():
    step("sketch.rectangle", [(60, 30), (60, 45)], "a rectangle of no width")
    step("sketch.rectangle", [(60, 30), (75, 30)], "a rectangle of no height")
    step("sketch.rectangle_3pt", [(60, 30), (75, 30), (90, 30)], "a 3-point rectangle on one line")


def test_6_three_points_on_one_line():
    step("sketch.arc", [(100, 0), (120, 0), (110, 0)], "a 3-point arc on one line")
    step("sketch.circle_3pt", [(100, 10), (110, 10), (120, 10)], "a 3-point circle on one line")


def test_7_circle_on_a_corner():
    b = step("sketch.circle", [(20, 0), (25, 0)], "a circle centred on the chain's corner")
    v = lay()
    c = v.arcs[-1][0]
    assert any(c in ln for ln in v.lines) or any(dist(v.pts[c], v.pts[k]) < 1e-9 for k in v.lines[0]), "centre at %s, %s" % (v.pts[c], ST.get("last_prompt"))
    pull_each([(0, 0)], "circle on the corner")
    corner = v.lines[0]
    assert any(dist(v.pts[c], v.pts[k]) < 1e-6 for k in corner), "the circle left the corner when it was pulled"


def test_8_arc_from_an_end():
    step("sketch.arc_center", [(35, 25), (45, 25), (35, 35)], "a centre arc on the line's end")
    pull_each([(45, 25)], "centre arc")


def test_9_slot_and_polygon_small():
    step("sketch.slot", [(140, 40), (141, 40), (140.5, 40.3)], "a slot 1 mm long")
    step("sketch.polygon", [(170, 40), (170.5, 40)], "a polygon 0.5 mm across")


def test_10_spline_of_two_points_and_of_one():
    step("sketch.spline", [(100, 60), (120, 70)], "a spline of two points", enter=True)
    step("sketch.spline", [(100, 80)], "a spline of one point", enter=True)


def test_11_point_on_a_line():
    v = lay()
    b = step("sketch.point", [(10, 0)], "a point on the chain's base")
    pull_each([(0, 0)], "point on a line")


def test_12_line_through_a_circle_centre_to_its_rim():
    step("sketch.circle", [(150, 90), (160, 90)], "a circle")
    step("sketch.line_single", [(150, 90), (160, 90)], "a line from the centre to the rim point")
    pull_each([(160, 90)], "line centre to rim")


def test_13_rounded_rectangle_corner_bigger_than_side():
    step("sketch.rectangle_rounded", [(100, 100), (110, 106), (108, 104)], "a rounded rectangle, rounding near half")


def test_14_finish_and_open_again():
    finish_and_reopen()
    run("sketch.cancel", 1500)


def test_99_cleanup():
    cleanup()


harness.run([test_0_a_sketch, test_1_chain_closed_on_its_start, test_2_line_from_an_end_already_there,
             test_3_line_ending_on_a_line, test_4_two_clicks_on_one_spot, test_5_rectangle_of_no_width,
             test_6_three_points_on_one_line, test_7_circle_on_a_corner, test_8_arc_from_an_end,
             test_9_slot_and_polygon_small, test_10_spline_of_two_points_and_of_one, test_11_point_on_a_line,
             test_12_line_through_a_circle_centre_to_its_rim, test_13_rounded_rectangle_corner_bigger_than_side,
             test_14_finish_and_open_again, test_99_cleanup])
