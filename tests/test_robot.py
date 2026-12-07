import copy
import csv
import hashlib
import io
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import cv2 as cv
import numpy as np
from scipy.io import wavfile

from xylo.__main__ import get_score, main, write_scan
from xylo.audio import fundamental, ring_report, timing_report
from xylo.motion import MAX_FRAMES, Planner
from xylo.rig import Rig, read_json, save_json
from xylo.simulation import ROOT, fixture, run_demo
from xylo.transport import exchange, transfer, wait_done
from xylo.vision import calibrate, scan


def example():
    return Rig(read_json(ROOT / "config/example.json"))


class GeometryTests(unittest.TestCase):
    def test_forward_inverse_with_offsets_and_signed_servo(self):
        data = example().data
        data["arm"].update(tool_up_mm=12, shoulder_radial_mm=9)
        rig = Rig(data)
        for target in ([150, 50, 55], [169, -81, 63], [94, 0, 111]):
            np.testing.assert_allclose(rig.forward(rig.angles(target)), target, atol=1e-7)
        servo = rig.servos[1]
        self.assertLess(servo.pulse(52), servo.pulse(48))

    def test_unreachable_singular_and_servo_limits(self):
        rig = example()
        for target in ([590, 0, 30], [0, 0, 80], [230, 0, 63], [-130, 0, 65]):
            with self.subTest(target=target), self.assertRaises(ValueError):
                rig.angles(target)
        with self.assertRaises(ValueError):
            rig.servos[0].pulse(120)

    def test_invalid_rig_and_demo_cannot_drive(self):
        data = example().data
        with self.assertRaises(ValueError):
            Rig(data).require_hardware()
        data["servos"][2]["channel"] = data["servos"][0]["channel"]
        with self.assertRaises(ValueError):
            Rig(data)


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.rig = example()
        self.frame, _ = fixture(self.rig)
        self.cal = calibrate(self.rig, self.frame)

    def test_moved_and_reversed_instrument(self):
        for angle in (-8, 0, 7, 180):
            with self.subTest(angle=angle):
                frame, truth = fixture(self.rig, (4, -2), angle)
                result, _ = scan(self.rig, frame, self.cal)
                for note, xyz in result["targets_mm"].items():
                    self.assertLess(np.linalg.norm(np.array(xyz) - truth[note]), 0.6)

    def test_fallback_frame_dots_with_measured_offsets(self):
        data = self.rig.data
        data["camera"].update(mode="dots", short_side_mm=[4, 9], long_side_mm=[4, 9])
        for bar in data["bars"]:
            bar["mark_offset_mm"] = [1, 16]
        rig = Rig(data)
        frame, truth = fixture(rig, (2, 0), 6)
        mapped, _ = scan(rig, frame, self.cal)
        for n, v in mapped["targets_mm"].items():
            self.assertLess(np.linalg.norm(np.asarray(v) - truth[n]), 0.7)

    def test_fifth_point_rejects_bad_measurement(self):
        data = copy.deepcopy(self.rig.data)
        data["camera"]["reference_xy_mm"][4][0] += 14
        with self.assertRaisesRegex(ValueError, "Independent"):
            calibrate(Rig(data), self.frame)

    def test_lost_marker_and_camera_movement(self):
        frame = cv.warpAffine(self.frame, np.float32([[1, 0, 25], [0, 1, 10]]), (960, 540))
        with self.assertRaisesRegex(ValueError, "reference positions"):
            scan(self.rig, frame, self.cal)
        with self.assertRaisesRegex(ValueError, "Missing marker"):
            scan(self.rig, np.zeros_like(self.frame), self.cal)

    def test_failed_rescan_invalidates_old_map(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            write_scan(out, self.rig, self.frame, self.cal)
            broken, _ = fixture(self.rig, omit="G5")
            with self.assertRaisesRegex(ValueError, "expected 8"):
                write_scan(out, self.rig, broken, self.cal)
            self.assertFalse(read_json(out / "scan.json")["valid"])
            self.assertTrue((out / "mask.png").is_file())


class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rig = example()
        _, cls.targets = fixture(cls.rig)

    def test_tempo_score_park_and_hardware_limits(self):
        for bpm in (60, 90):
            plan = Planner(self.rig).build(self.targets, get_score("buns", self.rig), bpm)
            frames = plan["frames"]
            self.assertLess(len(frames), MAX_FRAMES)
            self.assertEqual(frames[0][1:], frames[-1][1:])
            self.assertEqual(sum(f[0] for f in frames), plan["duration_ms"])
            self.assertEqual(len(plan["cues"]), 17)
            for cue in plan["cues"]:
                self.assertLessEqual(
                    abs(cue["impact_ms"] - plan["cues"][0]["impact_ms"] - 60000 / bpm * cue["beat"]), 0.51
                )
                self.assertEqual(cue["impact_ms"] - cue["stroke_start_ms"], 140)
            for _, *pulse in frames:
                for p, s in zip(pulse, self.rig.servos):
                    self.assertTrue(s.limits_us[0] <= p <= s.limits_us[1])

    def test_pose_table_matches_buffer_for_strikes_and_hover(self):
        for hover_only in (False, True):
            plan = Planner(self.rig).build(self.targets, [("E5", 1), ("D5", 1)], 60, hover_only)
            frames_by_time = {}
            elapsed = 0
            for duration, *pulses in plan["frames"]:
                elapsed += duration
                frames_by_time[elapsed] = pulses
            rows = plan["joint_commands"]
            phases = ["hover"] if hover_only else ["hover", "brake", "returned_to_hover"]
            self.assertEqual([r["phase"] for r in rows], phases * 2)
            for row in rows:
                xyz = [row[axis + "_mm"] for axis in ("x", "y", "z")]
                degrees = [row[j + "_deg"] for j in ("yaw", "shoulder", "elbow")]
                pulses = [row[j + "_us"] for j in ("yaw", "shoulder", "elbow")]
                self.assertEqual(frames_by_time[row["time_ms"]], pulses)
                np.testing.assert_allclose(self.rig.forward(degrees), xyz, atol=0.005)

    def test_execution_receipt_distinguishes_rehearsal_done_and_failed_reuse(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            root = Path(folder)
            cfg = read_json(ROOT / "config/example.json")
            cfg.update(rig_id="test-only", hardware_calibrated=True)
            save_json(root / "rig.json", cfg)
            out = root / "take"
            command = [
                "tap",
                "--rig",
                str(root / "rig.json"),
                "--note",
                "E5",
                "--xy",
                "155",
                "-30",
                "--hover-only",
                "--out",
                str(out),
            ]
            main(command)
            self.assertEqual(read_json(out / "execution.json")["status"], "planned")
            with patch("xylo.__main__.perform") as mock_port:
                main([*command, "--port", "mock-port"])
                mock_port.assert_called_once()
            receipt = read_json(out / "execution.json")
            self.assertEqual(receipt["status"], "controller_completed")
            self.assertTrue(receipt["hover_only"])
            self.assertEqual(
                receipt["trajectory_sha256"],
                hashlib.sha256((out / "trajectory.json").read_bytes()).hexdigest(),
            )
            with (
                patch("xylo.__main__.perform", side_effect=RuntimeError("test disconnect")),
                self.assertRaisesRegex(RuntimeError, "disconnect"),
            ):
                main([*command, "--port", "mock-port"])
            self.assertEqual(read_json(out / "execution.json")["status"], "incomplete")

    def test_quick_score_reject_or_rescale_as_one_piece(self):
        score = get_score("buns-eighths", self.rig)
        with self.assertRaisesRegex(ValueError, "ceiling"):
            Planner(self.rig).build(self.targets, score, 150)
        plan = Planner(self.rig).build(self.targets, score, 150, fit=True)
        self.assertLess(plan["bpm"], 90)
        self.assertEqual(len(score), len(plan["cues"]))

    def test_recorded_long_jump_limits_allowed_bpm(self):
        cfg = copy.deepcopy(self.rig.data)
        cfg["motion"]["measured_cycle_ms"]["leap"] = 1400
        plan = Planner(Rig(cfg)).build(self.targets, [("C5", 1), ("C6", 1)], 90, fit=True)
        self.assertLess(plan["bpm"], 43)
        self.assertEqual(plan["limiting_pair"]["cycle_ms"], 1400)

    def test_hover_rest_and_repeated_note(self):
        plan = Planner(self.rig).build(
            self.targets, [("REST", 0.5), ("E5", 1), ("REST", 0.25), ("E5", 1)], 60, True
        )
        self.assertEqual(plan["cues"][1]["impact_ms"] - plan["cues"][0]["impact_ms"], 1250)
        for _, *pulses in plan["frames"]:
            angles = [
                s.reference_deg + (u - s.reference_us) / s.us_per_deg
                for u, s in zip(pulses, self.rig.servos)
            ]
            self.assertGreater(self.rig.forward(angles)[2], self.rig.travel_z - 0.5)

    def test_unknown_note_and_overspeed_downstroke(self):
        with self.assertRaisesRegex(ValueError, "unmapped"):
            Planner(self.rig).build(self.targets, [("G#9", 1)], 60)
        data = copy.deepcopy(self.rig.data)
        data["motion"].update(down_ms=10, impact_lag_ms=8)
        with self.assertRaisesRegex(ValueError, "joint-speed"):
            Planner(Rig(data)).build(self.targets, [("C5", 1)], 60)

    def test_delayed_flexible_impact_after_braking(self):
        data = copy.deepcopy(self.rig.data)
        data["motion"]["impact_lag_ms"] = 175
        cues = Planner(Rig(data)).build(self.targets, [("E5", 1), ("D5", 1)], 90)["cues"]
        self.assertTrue(all(c["impact_ms"] - c["stroke_start_ms"] == 175 for c in cues))
        self.assertAlmostEqual(cues[1]["impact_ms"] - cues[0]["impact_ms"], 60000 / 90, delta=1)

    def test_heartbeat_reply_after_done_precedes_next_ack(self):
        for reply in (b"OK\n", b"ERR config\n", b""):
            with self.subTest(reply=reply):
                port = Mock()
                port.readline.side_effect = [b"DONE\n", b"PONG\n", reply]
                wait_done(port, 200)
                if reply == b"OK\n":
                    exchange(port, "CFG")
                else:
                    with self.assertRaisesRegex(RuntimeError, "ERR config|timeout"):
                        exchange(port, "CFG")
                port.write.assert_called_once_with(b"CFG\n")

    def test_transport_uses_measured_rig_and_full_buffer(self):
        class Echo:
            def __init__(self):
                self.lines = []

            def write(self, packet):
                self.lines.append(packet.decode().strip())

            def readline(self):
                return b"RUNNING\n" if self.lines[-1] == "RUN" else b"OK\n"

        io = Echo()
        cfg = copy.deepcopy(self.rig.data)
        cfg.update(rig_id="test-bench", hardware_calibrated=True)
        rig = Rig(cfg)
        plan = Planner(rig).build(self.targets, [("C5", 1)], 60)
        with self.assertRaises(ValueError):
            transfer(io, self.rig, plan)
        self.assertEqual(io.lines, [])
        transfer(io, rig, plan)
        self.assertEqual(io.lines[1], f"LOAD {len(plan['frames'])}")
        self.assertEqual(len([s for s in io.lines if s.startswith("P ")]), len(plan["frames"]))
        self.assertEqual(io.lines[-1], "RUN")


def recording(path, events, tau=0.095):
    fs = 24000
    total = max(t for t, _ in events) + 1.4
    sound = np.zeros(round(fs * total))
    for onset, note in events:
        t = np.arange(round(fs * 1.1)) / fs
        tone = (
            0.52 * (1 - np.exp(-t / 0.0015)) * np.exp(-t / tau) * np.sin(2 * np.pi * fundamental(note) * t)
        )
        start = round(onset * fs)
        sound[start : start + len(t)] += tone
    wavfile.write(path, fs, np.int16(np.clip(sound, -1, 1) * 32767))


class EvidenceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is optional for checking the preview script")
    def test_preview_script_parses(self):
        template = (ROOT / "xylo/preview-template.html").read_text(encoding="utf-8")
        code = template.rsplit("<script>", 1)[1].split("</script>", 1)[0]
        subprocess.run(["node", "--check", "-"], input=code, text=True, check=True, capture_output=True)

    def test_first_onset_alignment_missing_and_wrong_note(self):
        rig = example()
        _, targets = fixture(rig)
        plan = Planner(rig).build(targets, [("C5", 1), ("D5", 1), ("E5", 1), ("C5", 1)], 90)
        base = plan["cues"][0]["impact_ms"]
        events = [(0.5 + (c["impact_ms"] - base) / 1000, c["note"]) for c in plan["cues"]]
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "notes.wav"
            recording(f, events)
            good = timing_report(rig, plan, f)
            self.assertEqual(good["correct_percent"], 100)
            self.assertEqual(good["within_50ms_percent"], 100)
            self.assertAlmostEqual(good["measured_bpm"], 90, delta=0.5)
            recording(f, [events[0], (events[2][0], "D5"), events[3]])
            bad = timing_report(rig, plan, f)
            self.assertEqual(bad["missing"], 1)
            self.assertEqual(bad["correct_percent"], 50)
            recording(f, [*events, (events[-1][0] + 0.32, "B5")])
            extra = timing_report(rig, plan, f)
            self.assertEqual(extra["extra_attacks"], 1)

    def test_ring_decay_and_shortened_notes(self):
        with tempfile.TemporaryDirectory() as folder:
            ref, robot = Path(folder) / "hand.wav", Path(folder) / "robot.wav"
            recording(ref, [(0.4 + i, "G5") for i in range(5)], 0.1)
            recording(robot, [(0.4 + i, "G5") for i in range(10)], 0.095)
            result = ring_report(ref, robot, fundamental("G5"))
            self.assertTrue(result["audio_target_met"], result)
            self.assertGreater(result["decay_ratio"], 0.85)
            recording(robot, [(0.4 + i, "G5") for i in range(10)], 0.035)
            self.assertFalse(ring_report(ref, robot, fundamental("G5"))["audio_target_met"])

    def test_offline_demo_generates_preview_and_score_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            metrics = run_demo(out)
            self.assertEqual(metrics["note_events"], 17)
            self.assertEqual(len(metrics["placements"]), 3)
            self.assertTrue(all(p["max_center_error_mm"] < 0.6 for p in metrics["placements"]))
            self.assertIn("application/json", (out / "preview.html").read_text(encoding="utf-8"))
            with (out / "onsets.csv").open() as file:
                self.assertEqual(len(list(csv.DictReader(file))), 17)
            with (out / "joint-commands.csv").open() as file:
                self.assertEqual(len(list(csv.DictReader(file))), 51)


if __name__ == "__main__":
    unittest.main()
