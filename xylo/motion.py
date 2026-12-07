"""Plan in Cartesian space, solve IK, and buffer the entire score before motion."""

import csv
import math
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import numpy as np

from .rig import save_json, vector

MAX_FRAMES = 640


def read_score(path, rig):
    if str(path).lower() == "scale":
        return [(n, 1.0) for n in rig.notes]
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["note", "beats"]:
            raise ValueError("Score CSV must start with note,beats")
        return [(row["note"].strip(), float(Fraction(row["beats"].strip()))) for row in reader]


@dataclass
class PathSection:
    duration: int
    samples: list


class Planner:
    def __init__(self, rig):
        self.rig = rig
        self.m = rig.motion
        self.speeds = np.array([s.max_deg_s for s in rig.servos])

    def section(self, start, end, fixed_ms=None):
        start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
        distance = float(np.linalg.norm(end - start))
        if distance < 1e-6:
            return PathSection(0, [])
        if np.linalg.norm((end - start)[:2]) > 1e-6 and min(start[2], end[2]) < self.rig.travel_z - 1e-6:
            raise ValueError("Lateral travel must clear all bars and mounting pins")
        duration = (
            math.ceil(1500 * distance / self.m["travel_mm_s"]) if fixed_ms is None else round(fixed_ms)
        )
        duration = max(2, duration)
        for _ in range(5):
            count = max(2, math.ceil(duration / self.m["sample_ms"]))
            times = np.rint(np.linspace(0, duration, count + 1)).astype(int)
            u = times / duration
            positions = start + (3 * u * u - 2 * u * u * u)[:, None] * (end - start)
            angles = np.array([self.rig.angles(pos) for pos in positions])
            dt = np.diff(times)
            velocity = abs(np.diff(angles, axis=0)) * 1000 / dt[:, None]
            ratio = float(np.max(velocity / self.speeds))
            if ratio <= 1.0001:
                samples = [(int(t), self.rig.pulses(q)) for t, q in zip(dt, angles[1:], strict=True)]
                return PathSection(duration, samples)
            if fixed_ms is not None:
                raise ValueError(
                    f"Stroke exceeds loaded joint-speed limit; increase its duration above {math.ceil(duration * ratio)} ms"
                )
            duration = math.ceil(duration * ratio * 1.04)
        raise ValueError("Cannot find a feasible joint-speed profile for this move")

    def build(self, targets, score, bpm, hover_only=False, fit=False):
        if not math.isfinite(bpm) or bpm <= 0:
            raise ValueError("BPM must be positive")
        onsets, beat = [], 0.0
        for note, beats in score:
            if not math.isfinite(beats) or beats <= 0:
                raise ValueError("Durations in beats must be positive")
            if note != "REST":
                if note not in targets or note not in self.rig.bars:
                    raise ValueError(f"Score requests an unmapped note {note}")
                onsets.append((note, beat))
            beat += beats
        if not onsets:
            raise ValueError("Score contains no playable note")

        hover, brake, strikes = {}, {}, {}
        for note in dict.fromkeys(n for n, _ in onsets):
            point = vector(targets[note], 3, note)
            if abs(point[2] - self.rig.bars[note]["z_mm"]) > 1e-6:
                raise ValueError(f"{note} height differs from the bench configuration")
            hover[note] = np.array([point[0], point[1], self.rig.travel_z])
            brake[note] = point + [0, 0, self.m["brake_gap_mm"]]
            strikes[note] = (
                self.section(hover[note], brake[note], self.m["down_ms"]),
                self.section(brake[note], hover[note], self.m["up_ms"]),
            )
        transitions = {}
        limits = []
        settle = round(self.m["settle_ms"])
        measured = self.m.get("measured_cycle_ms", {})
        for (a, ba), (b, bb) in pairwise(onsets):
            pair = (a, b)
            if pair not in transitions:
                transitions[pair] = self.section(hover[a], hover[b])
            steps = abs(self.rig.notes.index(a) - self.rig.notes.index(b))
            kind = "repeat" if steps == 0 else "adjacent" if steps == 1 else "leap"
            floor = float(measured.get(kind, 0))
            if not math.isfinite(floor) or floor < 0:
                raise ValueError("Measured cycle times must be nonnegative milliseconds")
            cycle = max(floor, sum(s.duration for s in strikes[a]) + transitions[pair].duration + settle)
            limits.append((60000 * (bb - ba) / (cycle + 2), a, b, cycle))
        limiting = min(limits, default=None)
        actual = bpm
        if limiting and bpm > limiting[0]:
            if not fit:
                raise ValueError(
                    f"{limiting[1]} to {limiting[2]} needs {limiting[3]:.0f} ms; ceiling {limiting[0]:.2f} BPM. Lower tempo or use --fit-tempo"
                )
            actual = math.floor(limiting[0] * 100) / 100
            if actual <= 0:
                raise ValueError("Score spacing is too small to play")

        pulses = self.rig.pulses(self.rig.angles(self.rig.park))
        frames = [(0, pulses)]
        cues = []
        joint_commands = []
        now = 0

        def append_move(section):
            nonlocal now
            frames.extend(section.samples)
            now += section.duration

        def wait_until(deadline):
            nonlocal now
            if deadline < now:
                raise ValueError("A note cannot meet its deadline")
            while now < deadline:
                dt = min(65535, deadline - now)
                frames.append((dt, frames[-1][1]))
                now += dt
                if len(frames) > MAX_FRAMES:
                    raise ValueError("Score exceeds controller capacity")

        def stroke_or_hold(section):
            if hover_only:
                wait_until(now + section.duration)
            else:
                append_move(section)

        def record_pose(note, phase, xyz):
            angles = self.rig.angles(xyz)
            yaw_us, shoulder_us, elbow_us = frames[-1][1]
            joint_commands.append(
                {
                    "event": len(cues),
                    "note": note,
                    "phase": phase,
                    "time_ms": now,
                    "x_mm": round(float(xyz[0]), 3),
                    "y_mm": round(float(xyz[1]), 3),
                    "z_mm": round(float(xyz[2]), 3),
                    "yaw_deg": round(float(angles[0]), 3),
                    "shoulder_deg": round(float(angles[1]), 3),
                    "elbow_deg": round(float(angles[2]), 3),
                    "yaw_us": yaw_us,
                    "shoulder_us": shoulder_us,
                    "elbow_us": elbow_us,
                }
            )

        first = onsets[0][0]
        append_move(self.section(self.rig.park, hover[first]))
        lag = round(self.m["impact_lag_ms"])
        beat_zero = now + settle + lag
        previous = None
        for note, offset in onsets:
            if previous is not None:
                append_move(transitions[(previous, note)])
            impact = beat_zero + round(offset * 60000 / actual)
            wait_until(impact - lag)
            cues.append(
                {"note": note, "beat": offset, "stroke_start_ms": impact - lag, "impact_ms": impact}
            )
            down, up = strikes[note]
            record_pose(note, "hover", hover[note])
            stroke_or_hold(down)
            if not hover_only:
                record_pose(note, "brake", brake[note])
            stroke_or_hold(up)
            if not hover_only:
                record_pose(note, "returned_to_hover", hover[note])
            previous = note
        wait_until(max(now, beat_zero + round(beat * 60000 / actual)))
        append_move(self.section(hover[previous], self.rig.park))
        if len(frames) > MAX_FRAMES:
            raise ValueError(
                f"Score needs {len(frames)} frames; the Mega holds {MAX_FRAMES}. Use a shorter excerpt"
            )
        return {
            "format": 1,
            "rig_id": self.rig.name,
            "requested_bpm": bpm,
            "bpm": actual,
            "hover_only": hover_only,
            "duration_ms": now,
            "cues": cues,
            "joint_commands": joint_commands,
            "limiting_pair": None
            if limiting is None
            else {
                "from": limiting[1],
                "to": limiting[2],
                "cycle_ms": limiting[3],
                "ceiling_bpm": round(limiting[0], 2),
            },
            "frames": [[dt, *p] for dt, p in frames],
        }


def write_plan(out, plan):
    out = Path(out)
    save_json(out / "trajectory.json", plan)
    with (out / "onsets.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["note", "beat", "stroke_start_ms", "impact_ms"])
        writer.writeheader()
        writer.writerows(plan["cues"])
    if plan.get("joint_commands"):
        with (out / "joint-commands.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(plan["joint_commands"][0]))
            writer.writeheader()
            writer.writerows(plan["joint_commands"])
