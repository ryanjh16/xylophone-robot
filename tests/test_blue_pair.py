import unittest

import cv2 as cv
import numpy as np

from xylo.camera_note import BLUE_PAIR, SAVED_NOTE
from xylo.neighbor import guide_dark_blue, matches_hover, playing_edge
from xylo.vision import load_image


class BluePairTests(unittest.TestCase):
    def test_base_guide_measures_direction_and_leaves_striking_joints_fixed(self):
        start = (1340, 1166, 404)
        pose = start
        reference = load_image(SAVED_NOTE.with_name("hover.jpg"))
        light = load_image(BLUE_PAIR / "powered-light.jpg")
        h, w = light.shape[:2]

        def observe():
            dx = 3.5 * (pose[0] - start[0])
            return cv.warpAffine(light, np.float32([[1, 0, dx], [0, 1, 0]]), (w, h))

        def move(before, after):
            nonlocal pose
            self.assertEqual(before, pose)
            self.assertEqual(after[1:], start[1:])
            pose = after

        final = guide_dark_blue(start, reference, observe, move)
        self.assertLess(final[0], start[0])
        self.assertLessEqual(abs(playing_edge(observe(), "dark blue") - playing_edge(reference, "light blue")), .018*w)
        with self.assertRaisesRegex(ValueError, "did not approach"):
            guide_dark_blue(start, reference, lambda: light, lambda *_: None)

    def test_references_distinguish_the_two_bars(self):
        light = load_image(BLUE_PAIR / "returned-light.jpg")
        dark = load_image(BLUE_PAIR / "dark-hover.jpg")
        self.assertTrue(matches_hover(dark, dark, "dark blue"))
        self.assertFalse(matches_hover(light, dark, "dark blue"))
        with self.assertRaises(ValueError):
            playing_edge(np.zeros_like(light), "dark blue")
