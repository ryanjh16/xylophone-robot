import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from xylo.keyboard import COLORS, make_performance, note_travel
from xylo import keyboard_demo as demo
from xylo.keyboard_demo import PROFILE, head_in_reference, matches_head, matches_scene, score_for
from xylo.rig import read_json
from xylo.vision import load_image


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notes = read_json(PROFILE / "notes.json")["notes"]

    def test_scale_and_song_preserve_beats_and_immediate_rebound(self):
        for mode, count in (("SCALE", 15), ("SONG", 17), ("TRIO", 3)):
            score = score_for(mode)
            frames = make_performance(self.notes, score, 60)
            elapsed = np.cumsum([frame[0] for frame in frames]).tolist()
            self.assertEqual(len(score), count)
            beat = 0
            for color, beats in score:
                i = elapsed.index(round(beat * 1000))
                self.assertEqual(frames[i][1:], self.notes[color]["frames"][0][1:])
                self.assertEqual(frames[i + 1:i + 3], self.notes[color]["frames"][1:])
                beat += beats
            self.assertEqual(elapsed[-1], round(beat * 1000))

    def test_travel_to_and_from_extended_dark_red_is_monotone(self):
        red, outer = (self.notes[color]["frames"][0][1:] for color in ("red", "dark red"))
        for start, end in ((red, outer), (outer, red)):
            frames = note_travel(start, end, 480)
            self.assertEqual(frames[0][1:], start)
            self.assertEqual(frames[-1][1:], end)
            self.assertEqual(sum(f[0] for f in frames), 480)
            for j in range(3):
                samples = [f[j + 1] for f in frames]
                self.assertEqual(samples, sorted(samples, reverse=end[j] < start[j]))

    def test_camera_rejects_other_bars_and_blank_frame(self):
        images = {c: load_image(PROFILE / self.notes[c]["hover_image"]) for c in COLORS}
        for color, image in images.items():
            self.assertFalse(matches_scene(np.zeros_like(image), image))
            for other, reference in images.items():
                self.assertEqual(matches_scene(image, reference), color == other, (color, other))

    def test_infeasible_tempo_and_untaught_note(self):
        with self.assertRaisesRegex(ValueError, "too little time"):
            make_performance(self.notes, score_for("SCALE"), 100)
        with self.assertRaisesRegex(ValueError, "No taught stroke"):
            make_performance(self.notes, [("green", 1), ("white", 1)], 60)

    def test_visible_mallet_has_to_match_the_taught_height(self):
        image = load_image(PROFILE / self.notes["dark blue"]["hover_image"])
        head = head_in_reference(image)
        self.assertIsNotNone(head)
        self.assertTrue(matches_head(image, head))
        self.assertFalse(matches_head(image, head + np.array([0, head[2], 0])))

    def test_dark_replay_uses_post_repair_stroke(self):
        profile = PROFILE.parent / "secured-bracket"
        note = read_json(profile / "dark-blue.json")
        reference = load_image(profile / note["hover_image"])
        expected = head_in_reference(reference)
        self.assertIsNotNone(expected)
        self.assertFalse(matches_head(load_image(PROFILE / "dark-blue.jpg"), expected))
        camera = Mock(running=True)
        camera.read.return_value = (True, reference)
        with (
            TemporaryDirectory() as temp,
            patch.object(demo, "ROOT", Path(temp)),
            patch.object(demo, "LiveView", return_value=camera),
            patch.object(demo, "open_port", return_value=nullcontext(object())),
            patch.object(demo, "identify"),
            patch.object(demo, "play_frames") as prepare,
            patch.object(demo, "play") as perform,
            patch("builtins.input", side_effect=["", "", "PLAY", "test"])
        ):
            demo.main("DARK")
            self.assertEqual(list(prepare.call_args.args[2][0]), note["frames"][0])
            self.assertEqual(perform.call_args.args[1][:3], note["frames"])
            self.assertEqual(perform.call_count, 1)
            record = read_json(next(Path(temp).rglob("result.json")))
            self.assertEqual(record["score"], [["dark blue", 1]])
            camera.release.assert_called_once()
