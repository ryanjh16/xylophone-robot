import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from xylo import aim, first_tap
from xylo.rig import Rig, read_json


class TabletopTapTests(unittest.TestCase):
    def setUp(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        override = patch.object(first_tap, "ROOT", fixtures)
        override.start()
        self.addCleanup(override.stop)

    def replay(self, commands):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(first_tap, "RUNS", Path(folder)),
            patch.object(first_tap, "open_port"),
            patch.object(first_tap, "identify"),
            patch.object(first_tap, "play_frames") as send,
            patch("builtins.input", side_effect=commands),
            redirect_stdout(io.StringIO()),
        ):
            first_tap.main()
            logs = [read_json(p) for p in Path(folder).rglob("result.json")]
        return [call.args[2] for call in send.call_args_list], logs

    def test_tap_from_saved_hover_at_tabletop_height(self):
        # The last coarse step ends 12 mm above the plane. Approach the
        # observed endpoint using 10 fine steps, with an upward correction.
        commands = [""] + ["DOWN"] * 9 + ["FINE"] * 10 + ["UP", "FINE", "FINE"]
        moves, logs = self.replay(commands + ["READY", "TAP", "ring", ""])
        rig = Rig(read_json(first_tap.ROOT / "bench" / "rig.json"))
        self.assertEqual(moves[0][0][1:], first_tap.SHOULDER_UP)
        self.assertEqual(len(logs), 1)
        result = logs[0]
        self.assertAlmostEqual(result["commanded_brake_z_mm"], 2.75 * 25.4 + 2)
        self.assertEqual(result["observation"], "ring")
        self.assertEqual(result["frames_ms_us"], [list(f) for f in moves[-1]])
        for previous, following in zip(moves, moves[1:]):
            self.assertEqual(previous[-1][1:], following[0][1:])
        for frames in moves:
            for _, base, shoulder, elbow in frames:
                self.assertEqual(base, 1300)
                self.assertTrue(1050 <= shoulder <= 1287 and 750 <= elbow <= 876)
                angles = [s.reference_deg + (p - s.reference_us) / s.us_per_deg
                          for s, p in zip(rig.servos, (base, shoulder, elbow))]
                x, y, _ = rig.forward(angles)
                self.assertAlmostEqual(x, 253.59, delta=0.6)
                self.assertAlmostEqual(y, 0)
        stroke = moves[-1]
        self.assertEqual(stroke[0][1:], stroke[-1][1:])
        self.assertEqual(sum(f[0] for f in stroke), 300)
        at_bottom = np.where(np.cumsum([f[0] for f in stroke]) == 150)[0].item()
        self.assertEqual(stroke[at_bottom][1:], moves[-2][0][1:])

    def test_extended_descent_can_cross_previous_190_mm_floor(self):
        commands = [""] + ["LOWER"] * 14 + ["DOWN", "FINE", "UP", "FINE", "DOWN"]
        moves, logs = self.replay(commands + ["READY", "TAP", "miss", ""])
        self.assertEqual(len(moves), 1 + 14 + 5 + 2)
        rig = Rig(read_json(first_tap.ROOT / "bench" / "rig.json"))
        def tip(fr):
            angles = [s.reference_deg + (p - s.reference_us) / s.us_per_deg
                      for s, p in zip(rig.servos, fr[1:], strict=True)]
            return rig.forward(angles)

        origin = tip(moves[0][0])
        floor = origin[2] - 212
        self.assertLess(floor, rig.camera["plane_z_mm"] - first_tap.LIFT_MM - 76.2)
        for previous, following in zip(moves, moves[1:]):
            self.assertEqual(previous[-1][1:], following[0][1:])
        limits = list(map(int, first_tap.CONFIG.split()[3:]))
        for frames in moves:
            self.assertLess(sum(frame[0] for frame in frames), 1500)
            for frame in frames:
                self.assertEqual(frame[1], 1300)
                for i, pulse in enumerate(frame[1:]):
                    self.assertTrue(limits[3*i + 1] <= pulse <= limits[3*i + 2])
                x, y, z = tip(frame)
                np.testing.assert_allclose((x, y), origin[:2], atol=0.6)
                self.assertGreaterEqual(z, floor - 0.6)
        for i, frames in enumerate(moves[1:15], 1):
            self.assertEqual(sum(frame[0] for frame in frames), 800)
            expected_drop = 15 * i
            self.assertAlmostEqual(tip(frames[-1])[2], origin[2] - expected_drop, delta=0.6)
        self.assertEqual(len(logs), 1)
        self.assertAlmostEqual(logs[0]["commanded_brake_z_mm"], floor, delta=0.01)
        self.assertEqual(moves[-1][0][1:], moves[-1][-1][1:])

    def test_operator_can_cancel_before_any_strike(self):
        self.assertEqual(self.replay(["Q"]), ([], []))
        moves, logs = self.replay(["", "TAP", "Q"])
        self.assertEqual(len(moves), 1)  # Only prepare the known hover.
        self.assertFalse(logs)
        moves, logs = self.replay(["", "DOWN", "DOWN", "READY", ""])
        self.assertEqual(len(moves), 4)  # Prepare, descend twice, lift.
        self.assertFalse(logs)

    def test_aim_uses_current_pose_and_replays_only_the_taught_pitch_path(self):
        moves, logs = self.replay(["", "LOWER", "AIM", "FOLD", "UNDO", "BLUE",
                                   "HOVER", "PURPLE", "LOWER", "FOLD", "UNDO", "FOLD",
                                   "READY", "TAP", "ring"])
        self.assertEqual(len(logs), 1)
        # First alignment step folds B with the two other outputs held.
        entry = moves[1][-1][1:]
        self.assertEqual(moves[2][-1][1:], (*entry[:2], entry[2] - 16))
        self.assertEqual(moves[3][-1][1:], entry)
        hover = (entry[0] + 8, *entry[1:])
        after_shoulder = (hover[0], hover[1] - 4, hover[2])
        brake = (*after_shoulder[:2], after_shoulder[2] - 4)
        path = [hover, after_shoulder, brake]
        self.assertEqual(logs[0]["taught_path_us"], [list(p) for p in path])
        self.assertEqual([f[1:] for f in moves[-2]], list(reversed(path)))
        self.assertEqual([f[1:] for f in moves[-1]], path + [after_shoulder, hover])
        self.assertEqual(sum(f[0] for f in moves[-1]), 300)
        for previous, following in zip(moves, moves[1:]):
            self.assertEqual(previous[-1][1:], following[0][1:])

    def test_aim_allows_operator_jogs_and_keeps_the_taught_stroke_short(self):
        moves, logs = self.replay(["", "AIM", "PURPLE", "LIFT", "READY", "HOVER", "READY", "Q"])
        self.assertEqual([m[-1][1:] for m in moves],
                         [first_tap.SHOULDER_UP, (1292, 1287, 876), (1292, 1307, 876)])
        self.assertFalse(logs)
        moves, logs = self.replay(["", "AIM"] + ["BLUE"] * 15 + ["HOVER"] + ["LOWER"] * 15 + ["READY", ""])
        self.assertFalse(logs)
        self.assertEqual(len(moves[-1]), 16)
        self.assertEqual(sum(f[0] for f in moves[-1]), 600)
        self.assertEqual(moves[-1][0][1], 1300 + 15 * 8)

    def test_manual_fold_passes_last_bench_stop_one_command_at_a_time(self):
        moves, logs = self.replay(["", "LOWER", "LOWER", "AIM"] + ["FOLD"] * 4
                                  + ["FINE", "FOLD", "UNDO", "Q"])
        self.assertFalse(logs)
        self.assertEqual([m[-1][1:] for m in moves[2:]],
                         [(1300, 1264, elbow) for elbow in (806, 790, 774, 758, 742, 738, 742)])

    def test_manual_jogs_match_current_firmware_pulse_domain(self):
        self.assertEqual(aim.CONFIG, "CFG 64 25000 0 400 3000 1 400 3000 2 400 3000")
        for command, axis, start, endpoint in [
            ("PURPLE", 0, 403, 400), ("BLUE", 0, 2997, 3000),
            ("LOWER", 1, 403, 400), ("LIFT", 1, 2997, 3000),
            ("FOLD", 2, 403, 400), ("OPEN", 2, 2997, 3000),
        ]:
            with self.subTest(command=command):
                pose = list(first_tap.SHOULDER_UP)
                pose[axis] = start
                target = pose.copy()
                target[axis] = endpoint
                sent = []
                with patch("builtins.input", side_effect=[command, command, "UNDO", "Q"]), redirect_stdout(io.StringIO()):
                    aim.teach_bar(lambda frames, _, cfg: sent.append((frames, cfg)), pose)
                journey = [(0, *pose), (450, *target)]
                back = [(0, *target), (450, *pose)]
                self.assertEqual(sent, [(journey, aim.CONFIG), (back, aim.CONFIG)])

    def test_retuning_starts_at_last_hover_and_requires_another_tap_command(self):
        commands = [""] + ["DOWN"] * 9 + ["FINE"] * 10 + ["READY", "TAP", "miss", "TUNE"]
        moves, logs = self.replay(commands + ["FINE", "Q"])
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["observation"], "miss")
        self.assertEqual(moves[-1][0][1:], moves[-2][-1][1:])
        self.assertEqual(sum(f[0] for f in moves[-1]), first_tap.JOG_MS)

    def test_height_check_holds_each_joint_and_records_commands_before_a_tap(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(first_tap, "RUNS", Path(folder)),
            patch.object(first_tap, "open_port"),
            patch.object(first_tap, "identify"),
            patch.object(first_tap, "play_frames") as send,
            patch("builtins.input", side_effect=["CHECK", "", "", ""]),
            redirect_stdout(io.StringIO()),
        ):
            first_tap.main()
            poses = [call.args[2][-1][1:] for call in send.call_args_list]
            self.assertEqual(poses, [first_tap.SHOULDER_UP, first_tap.REST, first_tap.ELBOW_UP, first_tap.SHOULDER_UP])
            for call in send.call_args_list[1:]:
                self.assertEqual(call.args[1], first_tap.LIFT_CONFIG)
            trace = read_json(next(Path(folder).rglob("approach.json")))["completed_commands"]
            self.assertEqual([tuple(row["command_us"].values()) for row in trace], poses)
            self.assertIn("side-photo", trace[1]["stage"])
            self.assertFalse(list(Path(folder).rglob("result.json")))
        moves, logs = self.replay(["CHECK", "", "Q"])
        self.assertEqual(len(moves), 2)
        self.assertFalse(logs)
