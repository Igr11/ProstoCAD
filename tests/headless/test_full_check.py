"""The full check in a process of its own, with a time limit (the user, 2026-12-09: a gas fill valve from a parts
catalogue hung the program; the full check never ended on it). A check that runs out of time takes the shape as it
is, and the program goes on; the worker is kept between checks."""
import time
import unittest

import Part
from incad.core import full_check


class FullCheckTest(unittest.TestCase):
    def test_sound_shapes_and_the_kept_worker(self):
        self.assertFalse(full_check.faulty(Part.makeBox(10, 10, 10)))
        t = time.monotonic()
        self.assertFalse(full_check.faulty(Part.makeCylinder(5, 10)))
        self.assertLess(time.monotonic() - t, 1.0, "the worker is kept: no program started for each check")

    def test_out_of_time_is_taken_as_it_is(self):
        self.assertFalse(full_check.faulty(Part.makeSphere(5), limit=0.0))
        self.assertFalse(full_check.faulty(Part.makeBox(1, 1, 1)), "a new worker after the one that ran out of time")


if __name__ == "__main__":
    unittest.main()
