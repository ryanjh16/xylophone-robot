import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

from xylo import camera_note as note
from xylo.contact_camera import ContactView, correction, mallet_circle
from xylo.rig import read_json


class CameraNoteTests(unittest.TestCase):
    def test_replay_sends_saved_rebound_only_after_matching_powered_view(self):
        stroke = read_json(note.SAVED_NOTE)["frames"]
        reference = cv.imread(str(note.SAVED_NOTE.with_name("hover.jpg")))
        expected = note.hover_masks(reference)
        shifted = cv.warpAffine(reference, np.float32([[1, 0, 0], [0, 1, 120]]), (1280, 720))
        for matches in (True, False):
            moves = []
            frames = [reference] * 3 + ([reference] * 3 if matches else [shifted])
            with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
                  patch.object(note, "fresh_frame", side_effect=frames),
                  patch("builtins.input", side_effect=["TAP", "one ring"])):
                if matches:
                    note.replay(None, expected, stroke, moves.append, Path(folder))
                    self.assertEqual(moves[-1], stroke)
                    self.assertEqual(stroke[0][1:], stroke[-1][1:])
                    self.assertEqual(read_json(Path(folder) / "result.json")["observation"], "one ring")
                else:
                    with self.assertRaisesRegex(ValueError, "saved hover"):
                        note.replay(None, expected, stroke, moves.append, Path(folder))
                    self.assertEqual(len(moves), 1)
                    self.assertEqual(moves[0][0][1:], moves[0][-1][1:])

    def test_measured_contact_with_image_translation_and_lost_target(self):
        frame = cv.imread(str(note.REFERENCE))
        view = ContactView(frame)
        h, w = frame.shape[:2]
        shifted = cv.warpAffine(frame, np.float32([[1, 0, -12], [0, 1, -8]]), (w, h))
        error = view.observe(shifted) - view.goal
        np.testing.assert_allclose(error[:6], [-12, -8]*3, atol=2)
        np.testing.assert_allclose(error[6:], [-12, -8, 0], atol=6)
        with self.assertRaises(ValueError):
            view.observe(np.zeros_like(frame))

    def test_calibration_returns_to_hover_then_strike_rebounds(self):
        pose = note.START.copy()
        contact = pose + [0, -30, -14]
        frames_sent = []

        class SimulatedView:
            goal = contact

            def observe(self, frame):
                return pose.copy()

        def move(frames):
            frames_sent.append(frames)
            pose[:] = frames[-1][1:]

        with (tempfile.TemporaryDirectory() as folder,
              patch.object(note, "fresh_frame", return_value=None),
              patch("builtins.input", side_effect=["CAL", "STEP", "TAP", "ring"]),
              redirect_stdout(io.StringIO())):
            note.run(None, SimulatedView(), move, Path(folder))
            self.assertEqual(read_json(Path(folder) / "result.json")["observation"], "ring")
        for leg in frames_sent[2:7:2]:
            self.assertEqual(leg[-1][1:], tuple(note.START))
        self.assertEqual(frames_sent[-1][1][1:], tuple(contact))
        self.assertEqual(frames_sent[-1][0][1:], frames_sent[-1][-1][1:])

    def test_upper_rail_landmarks_work_with_lower_rail_out_of_view(self):
        frame = cv.imread(str(note.REFERENCE))
        view = ContactView(frame)
        h, w = frame.shape[:2]
        shifted = cv.warpAffine(frame, np.float32([[1, 0, 0], [0, 1, 232]]), (w, h))
        np.testing.assert_allclose(view.observe(shifted)[:6] - view.goal[:6], [0, 232]*3, atol=3)
        # A large blue patch alone cannot stand in for the separated playing face and end.
        shifted[:385, :] = 0
        with self.assertRaises(ValueError):
            view.observe(shifted)

    def test_dependent_axes_cannot_drive_a_strike(self):
        with self.assertRaises(ValueError):
            correction(np.ones((9, 3)), np.ones(9))

    def test_glare_and_image_crop_from_failed_base_calibration(self):
        crop = cv.imread(str(Path(__file__).parent / "fixtures" / "cropped-mallet-hover.png"))
        frame = np.full((720, 1280, 3), 100, dtype=np.uint8)
        frame[:crop.shape[0], :crop.shape[1]] = crop
        center = mallet_circle(frame)
        np.testing.assert_allclose(center, [35, 150, 158], atol=10)
        frame[:] = 100
        cv.rectangle(frame, (0, 0), (196, 308), (0, 210, 230), thickness=-1)
        with self.assertRaises(ValueError):
            mallet_circle(frame)

    def test_go_pauses_at_striking_distance_without_sending_a_tap(self):
        pose = note.START.copy()
        moves = []

        class View:
            goal = note.START + [72, 0, 0]

            def observe(self, frame):
                return pose.copy()

        def move(frames):
            moves.append(frames)
            pose[:] = frames[-1][1:]

        with (tempfile.TemporaryDirectory() as folder,
              patch.object(note, "fresh_frame", return_value=None),
              patch("builtins.input", side_effect=["GO", "Q"]),
              redirect_stdout(io.StringIO())):
            note.run(None, View(), move, Path(folder))
            status = read_json(Path(folder) / "status.json")
        self.assertIn("Within one short stroke", status["message"])
        self.assertGreater(pose[0], note.START[0])
        self.assertLess(pose[0], View.goal[0])
        self.assertTrue(all(len(frames) == 2 for frames in moves))
