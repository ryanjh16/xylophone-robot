from pathlib import Path
from contextlib import nullcontext
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np

from xylo import keyboard_demo, orientation
from xylo.vision import load_image


class OrientationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = orientation.ROOT / "examples/physical/orientation"
        cls.original = load_image(root / "original.jpg")
        cls.flipped = load_image(root / "flipped.jpg")

    def test_two_physical_placements(self):
        for frame, expected in ((self.original, "original"), (self.flipped, "flipped")):
            result, colors = orientation.row_direction(frame)
            self.assertEqual(result, expected)
            self.assertEqual(len(colors), 3)

    def test_tilted_row_near_bottom_of_frame(self):
        path = orientation.ROOT / "examples/physical/orientation/flipped-low-row.png"
        result, colors = orientation.row_direction(load_image(path))
        self.assertEqual((result, colors), ("flipped", ["green", "yellow", "orange"]))

    def test_cropped_end_and_conflicting_frames_do_not_decide_orientation(self):
        end = load_image(keyboard_demo.PROFILE / "purple.jpg")
        self.assertEqual(orientation.row_direction(end)[0], "unknown")
        self.assertEqual(orientation.row_direction(np.zeros_like(end))[0], "unknown")
        mixed = iter([self.original, self.flipped] * 6)
        self.assertEqual(orientation.observe(lambda: (True, next(mixed)))[0], "unknown")

    def test_original_score_rejects_flipped_instrument_before_serial(self):
        camera = Mock()
        camera.read.return_value = (True, self.flipped)
        with (
            TemporaryDirectory() as tmp,
            patch.object(keyboard_demo, "ROOT", Path(tmp)),
            patch.object(keyboard_demo, "LiveView", return_value=camera),
            patch.object(keyboard_demo, "open_port") as port,
            patch("builtins.input", side_effect=["60", ""])
        ):
            with self.assertRaisesRegex(ValueError, "Flipped row"):
                keyboard_demo.main("TRIO")
            port.assert_not_called()
            camera.release.assert_called_once()

    def test_survey_moves_only_the_base_and_returns_on_second_view(self):
        camera = Mock(running=True)
        dark = load_image(keyboard_demo.PROFILE / "dark-blue.jpg")
        feed = iter([dark] * 12 + [self.flipped] * 3)
        camera.read.side_effect = lambda: (True, next(feed))
        with (
            TemporaryDirectory() as temp,
            patch.object(orientation, "ROOT", Path(temp)),
            patch("xylo.rig.read_json", return_value={"frames": [[0, 1267, 1224, 440]]}),
            patch("xylo.live_view.LiveView", return_value=camera),
            patch("xylo.base_reference.open_port", return_value=nullcontext(object())),
            patch("xylo.transport.identify"),
            patch("xylo.base_reference.play_frames"),
            patch("xylo.keyboard.play") as travel,
            patch.object(orientation, "sleep"),
            patch("builtins.input", side_effect=["", "SCAN"])
        ):
            orientation.survey()
            out, back = [call.args[1] for call in travel.call_args_list]
            self.assertEqual(out[0][1:], back[-1][1:])
            self.assertEqual(out[-1][1:], back[0][1:])
            self.assertTrue(all(f[2:] == [1224, 440] for f in out + back))
            self.assertEqual(len(list(Path(temp).rglob("station-*.jpg"))), 2)
