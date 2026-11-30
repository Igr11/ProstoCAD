"""The 0.18 sketch's constraints and sizes at their edges, clicked as a person clicks (the user, 2026-11-29: every button,
every case): one that holds already, two that fight (Horizontal then Vertical, Perpendicular on Parallel lines), a line
picked twice, the two ends of one line made one, Equal of a line and a circle, sizes of 0, below 0, huge, a size more
than the sketch needs; a refusal changes nothing, a constraint set is met and every point pulled keeps it."""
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


def con(cmd, clicks, what):
    """A constraint by clicks; what it did: 'set', 'refused' (nothing changed) — the sketch checked either way."""
    was, xy = state(), coords()
    run(cmd, 300)
    for x, y in clicks:
        click(x, y)
    done()
    ok(what)
    got = "refused" if (state(), coords()) == (was, xy) else "set"
    trace(what, ":", got, "|", ST.get("last_prompt"))
    ST.setdefault("said", []).append((what, got, ST.get("last_prompt")))
    return got


def size(clicks, place, text, what):
    was, xy = state(), coords()
    run("sketch.dimension", 300)
    for x, y in clicks:
        click(x, y)
    click(*place)
    harness.pump(300)
    typed(text)
    done()
    ok(what)
    got = "refused" if (state(), coords()) == (was, xy) else "set"
    trace(what, ":", got, "|", ST.get("last_prompt"))
    return got


def length(i):
    v = lay()
    a, b = v.lines[i]
    return dist(v.pts[a], v.pts[b])


def test_0_a_sketch():
    start()


def test_1_holds_already():
    i = line((10, 10), (40, 10))
    assert con("sketch.horizontal", [(25, 10)], "Horizontal on a level line") == "refused"


def test_2_horizontal_then_vertical():
    i = line((10, 30), (40, 38))
    assert con("sketch.horizontal", [(25, 34)], "Horizontal") == "set"
    p, q = lay().lines[i]
    y = lay().pts[p].y()
    assert con("sketch.vertical", [(25, y)], "Vertical on a level line") == "refused"
    pull_each([(40, y)], "level line")


def test_3_parallel_then_perpendicular():
    a = line((60, 10), (90, 15))
    b = line((60, 25), (90, 33))
    assert con("sketch.parallel", [(75, 12.5), (75, 29)], "Parallel") == "set"
    v = lay()
    m = (v.pts[v.lines[b][0]] + v.pts[v.lines[b][1]]) / 2
    n = (v.pts[v.lines[a][0]] + v.pts[v.lines[a][1]]) / 2
    assert con("sketch.perpendicular", [(m.x(), m.y()), (n.x(), n.y())], "Perpendicular on Parallel lines") == "refused"


def test_4_a_line_picked_twice():
    i = line((110, 10), (140, 20))
    for cmd in ("sketch.parallel", "sketch.perpendicular", "sketch.equal", "sketch.collinear"):
        con(cmd, [(125, 15), (125, 15)], "%s of a line with itself" % cmd)


def test_5_both_ends_of_one_line_made_one():
    i = line((150, 10), (180, 10))
    assert con("sketch.coincident", [(150, 10), (180, 10)], "Coincident of a line's own ends") == "refused"


def test_6_equal_line_and_circle():
    run("sketch.circle", 300)
    click(30, 70)
    click(36, 70)
    done()
    i = line((50, 60), (70, 60))
    con("sketch.equal", [(60, 60), (36, 70)], "Equal of a line and a circle")


def test_7_tangent_through_the_centre():
    run("sketch.circle", 300)
    click(100, 70)
    click(106, 70)
    done()
    i = line((80, 70), (91, 70))  # on the circle's diameter line, clear of its centre
    assert con("sketch.tangent", [(85, 70), (100, 76)], "Tangent of a line through the centre") == "set"
    v = lay()
    c, a, _b = v.arcs[-1]
    p, q = (v.pts[k] for k in v.lines[i])
    u = q - p
    d = abs(u.x() * (v.pts[c].y() - p.y()) - u.y() * (v.pts[c].x() - p.x())) / dist(p, q)
    assert abs(d - dist(v.pts[c], v.pts[a])) < 1e-6, "not tangent: %.4f from the centre, radius %.4f" % (d, dist(v.pts[c], v.pts[a]))


def test_8_fixed_both_ends_then_horizontal():
    i = line((130, 60), (160, 66))
    con("sketch.fix", [(130, 60)], "Fix one end")
    con("sketch.fix", [(160, 66)], "Fix the other end")
    assert con("sketch.horizontal", [(145, 63)], "Horizontal of a fixed slanted line") == "refused"


def test_9_sizes_zero_below_zero_huge():
    i = line((10, 100), (40, 100))
    L = length(i)
    for text in ("0", "-5", "0.0001"):
        size([(25, 100)], (25, 106), text, "a length of %s" % text)
        trace("length now", length(i))
        assert length(i) > 1e-6, "a length of %s made the line of no length" % text
    run("edit.undo", 300)  # back to about 30 long, so the clicks at x 25 hit it
    size([(25, 100)], (25, 106), "1000", "a length of 1000")
    assert abs(length(i) - 1000) < 1e-6, length(i)
    trace("length after 1000", length(i))
    run("edit.undo", 300)
    size([(25, 100)], (25, 106), "100000", "a length of 100000")
    trace("length after huge", length(i))
    run("edit.undo", 300)


def test_10_a_size_more_than_needed():
    i = line((60, 100), (90, 100))
    size([(75, 100)], (75, 106), "30", "the length")
    v = lay()
    a, b = v.lines[i]
    pa, pb = v.pts[a], v.pts[b]
    answer("Place Reference")
    size([(pa.x(), pa.y()), (pb.x(), pb.y())], ((pa.x() + pb.x()) / 2, pa.y() - 6), "20", "a second size of the same line")
    trace("driven ties", [t for t in v.ties if t.get("driven")])
    assert abs(length(i) - 30) < 1e-6 or abs(length(i) - 20) < 1e-6, length(i)


def test_11_size_on_a_fixed_line():
    v = lay()
    i = next(k for k, (a, b) in enumerate(v.lines) if dist(v.pts[a], P(130, 60)) < 0.3)
    m = (v.pts[v.lines[i][0]] + v.pts[v.lines[i][1]]) / 2
    answer("Place Reference")
    size([(m.x(), m.y())], (m.x(), m.y() + 6), "10", "a length of a line fixed at both ends")


def test_12_finish_and_open_again():
    trace("SAID", ST.get("said"))
    finish_and_reopen()
    run("sketch.cancel", 1500)


def test_99_cleanup():
    cleanup()


harness.run([test_0_a_sketch, test_1_holds_already, test_2_horizontal_then_vertical, test_3_parallel_then_perpendicular,
             test_4_a_line_picked_twice, test_5_both_ends_of_one_line_made_one, test_6_equal_line_and_circle,
             test_7_tangent_through_the_centre, test_8_fixed_both_ends_then_horizontal, test_9_sizes_zero_below_zero_huge,
             test_10_a_size_more_than_needed, test_11_size_on_a_fixed_line, test_12_finish_and_open_again,
             test_99_cleanup])
