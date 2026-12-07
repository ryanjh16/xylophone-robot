from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import cv2 as cv
import numpy as np

from xylo import flipped_orange as orange
from xylo import camera_note
from xylo.rig import read_json
from xylo.vision import load_image


class FlippedOrangeTests(unittest.TestCase):
    def test_flipped_scale_launcher_replays_final_take_and_parks(self):
        take = read_json(orange.SCALE_PROFILE / "center-trim-pass.json")
        survey = load_image(orange.PROFILE / "survey-detail.jpg")
        anchor = load_image(orange.PROFILE / "orange-hover.jpg")
        start = load_image(orange.SCALE_PROFILE / "dark-red-firmer-hover.jpg")
        camera = Mock(running=True)
        camera.read.side_effect = [(True, image) for image in (survey, anchor, start) for _ in range(3)]
        with (
            TemporaryDirectory() as tmp, patch.object(orange, "ROOT", Path(tmp)),
            patch.object(orange, "LiveView", return_value=camera),
            patch.object(orange, "open_port", return_value=nullcontext(object())),
            patch.object(orange, "identify"), patch.object(orange, "play_frames"),
            patch.object(orange, "sleep"), patch.object(orange, "play") as execute,
            patch("builtins.input", side_effect=["FLIPPED-SCALE", "", "PLAY"])
        ):
            camera_note.main()
            moves = [call.args[1] for call in execute.call_args_list]
            self.assertEqual(moves[-3], take["frames"])
            self.assertEqual(moves[-2][0][1:], take["frames"][-1][1:])
            self.assertEqual(moves[-1][-1][1:], [1267, 1224, 440])
            result = read_json(next(Path(tmp).rglob("result.json")))
            self.assertEqual(result["order"], take["order"])
            camera.release.assert_called_once()

    def test_pair_launcher_rehearses_arrival_before_replaying_confirmed_take(self):
        recorded = read_json(orange.YELLOW_PROFILE / "pair-60.json")
        survey = load_image(orange.PROFILE / "survey-detail.jpg")
        orange_view = load_image(orange.PROFILE / "orange-hover.jpg")
        yellow_view = load_image(orange.YELLOW_PROFILE / "pair-yellow-hover.jpg")
        # An orange face in the target region must not pass as yellow.
        for arrival, valid in ((yellow_view, True), (orange_view, False)):
            camera = Mock(running=True)
            camera.read.side_effect = ([(True, survey)] * 3 + [(True, orange_view)] * 3
                                       + [(True, arrival)] * (3 if valid else 8)
                                       + [(True, orange_view)] * 3)
            with (
                self.subTest(valid=valid), TemporaryDirectory() as tmp,
                patch.object(orange, "ROOT", Path(tmp)),
                patch.object(orange, "LiveView", return_value=camera),
                patch.object(orange, "open_port", return_value=nullcontext(object())),
                patch.object(orange, "identify"), patch.object(orange, "play_frames"),
                patch.object(orange, "sleep"), patch.object(orange, "play") as execute,
                patch("builtins.input", side_effect=["ORANGE-YELLOW", "", "PLAY"])
            ):
                if valid:
                    camera_note.main()
                else:
                    with self.assertRaisesRegex(ValueError, "yellow"):
                        camera_note.main()
                moves = [call.args[1] for call in execute.call_args_list]
                self.assertTrue(all(f[2:] == [1224, 440] for f in moves[3]))
                self.assertEqual(moves[3][-1][1], 1415)
                self.assertEqual(moves.count(recorded["frames"]), int(valid))
                if valid:
                    self.assertEqual(moves[-1][-1][1:], [1267, 1224, 440])
                else:
                    self.assertTrue(all(f[2] == 1224 for move in moves for f in move))
                camera.release.assert_called_once()

    def test_replay_uses_camera_before_strike(self):
        note = read_json(orange.PROFILE / "orange-01.json")
        survey = load_image(orange.PROFILE / "survey-detail.jpg")
        original = load_image(orange.PROFILE.parent / "orientation/original.jpg")
        hover = load_image(orange.PROFILE / note["hover_image"])
        # A different lateral position must fail even if orange remains visible.
        shifted = cv.warpAffine(hover, np.float32([[1, 0, 100], [0, 1, 0]]),
                                (hover.shape[1], hover.shape[0]))
        for survey_image, arrival, valid in ((survey, hover, True), (original, hover, False),
                                             (survey, shifted, False)):
            with self.subTest(valid=valid), TemporaryDirectory() as temp:
                camera = Mock(running=True)
                camera.read.side_effect = [(True, survey_image)] * 3 + [(True, arrival)] * 8
                with (
                    patch.object(orange, "ROOT", Path(temp)),
                    patch.object(orange, "LiveView", return_value=camera),
                    patch.object(orange, "open_port", return_value=nullcontext(object())),
                    patch.object(orange, "identify"),
                    patch.object(orange, "play_frames"),
                    patch.object(orange, "play") as execute,
                    patch.object(orange, "sleep"),
                    patch("builtins.input", side_effect=["", "PLAY"])
                ):
                    if valid:
                        orange.main()
                    else:
                        with self.assertRaises(ValueError):
                            orange.main()
                moves = [call.args[1] for call in execute.call_args_list]
                self.assertEqual(moves.count(note["frames"]), int(valid))
                if valid:
                    self.assertEqual(moves[-1][-1][1:], note["route"][0])
                camera.release.assert_called_once()
