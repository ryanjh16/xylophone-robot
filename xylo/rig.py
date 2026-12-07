"""Geometry, calibrated joint limits, and input files. Distances are in mm."""

import json
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, indent=2, allow_nan=False) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as f:
            temporary = Path(f.name)
            f.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def vector(value, length, name):
    result = np.asarray(value, dtype=float)
    if result.shape != (length,) or not np.isfinite(result).all():
        raise ValueError(f"{name} must contain {length} finite numbers")
    return result


@dataclass(frozen=True)
class Servo:
    name: str
    channel: int
    limits_deg: list
    reference_deg: float
    reference_us: float
    us_per_deg: float
    limits_us: list
    max_deg_s: float

    def validate(self):
        angles = vector(self.limits_deg, 2, self.name)
        limits = vector(self.limits_us, 2, self.name)
        vector([self.reference_deg, self.reference_us, self.us_per_deg, self.max_deg_s], 4, self.name)
        if not (
            type(self.channel) is int
            and 0 <= self.channel <= 15
            and angles[0] < angles[1]
            and 400 <= limits[0] < limits[1] <= 3000
            and self.us_per_deg != 0
            and self.max_deg_s > 0
            and all(int(v) == v for v in limits)
        ):
            raise ValueError(f"Invalid servo calibration for {self.name}")

    def pulse(self, angle):
        if not self.limits_deg[0] <= angle <= self.limits_deg[1]:
            raise ValueError(f"{self.name} at {angle:.1f} degrees exceeds {self.limits_deg}")
        result = round(self.reference_us + (angle - self.reference_deg) * self.us_per_deg)
        if not self.limits_us[0] <= result <= self.limits_us[1]:
            raise ValueError(f"{self.name} needs {result} us, outside {self.limits_us}")
        return result


class Rig:
    def __init__(self, data):
        self.data = data
        self.name = data["rig_id"]
        self.arm = data["arm"]
        self.motion = data["motion"]
        self.camera = data["camera"]
        self.notes = [item["note"] for item in data["bars"]]
        self.bars = {item["note"]: item for item in data["bars"]}
        if not self.name or len(self.notes) < 2 or len(set(self.notes)) != len(self.notes):
            raise ValueError("Give the rig a name and each bar a distinct note")
        self.servos = [Servo(**item) for item in data["servos"]]
        if len(self.servos) != 3 or len({s.channel for s in self.servos}) != 3:
            raise ValueError("Expected three distinct servo channels in yaw, shoulder, elbow order")
        for servo in self.servos:
            servo.validate()
        a, m, c = self.arm, self.motion, self.camera
        lengths = vector([a["upper_mm"], a["forearm_mm"], a["head_radius_mm"]], 3, "arm dimensions")
        if min(lengths) <= 0 or a["elbow_branch"] not in (-1, 1):
            raise ValueError("Positive link dimensions and elbow branch +1 or -1 are required")
        vector(
            [a["shoulder_z_mm"], a["shoulder_radial_mm"], a["tool_forward_mm"], a["tool_up_mm"]],
            4,
            "arm offsets",
        )
        if math.hypot(a["forearm_mm"] + a["tool_forward_mm"], a["tool_up_mm"]) < 1:
            raise ValueError("Measure the elbow-to-head offset")
        self.park = vector(a["park_mm"], 3, "park_mm")
        marks = np.asarray(c["reference_xy_mm"], dtype=float)
        if marks.shape != (5, 2) or not np.isfinite(marks).all():
            raise ValueError("Five measured XY marker centers are required")
        if not 5 <= c["low_marker_id"] < 50 or c["mode"] not in ("bars", "dots"):
            raise ValueError("Use a distinct low-end marker ID from 5 to 49 and mode bars or dots")
        for k in ("short_side_mm", "long_side_mm", "pitch_mm"):
            lo, hi = vector(c[k], 2, k)
            if not 0 < lo < hi:
                raise ValueError(f"Invalid camera range {k}")
        low, high = vector(c["hsv_low"], 3, "hsv_low"), vector(c["hsv_high"], 3, "hsv_high")
        if np.any(low < 0) or np.any(high > [179, 255, 255]) or np.any(high < low):
            raise ValueError("HSV bounds must be ordered and in OpenCV units")
        vector(
            [c["plane_z_mm"], c["row_error_mm"], c["plane_tolerance_mm"], c["check_tolerance_mm"]],
            4,
            "camera parameters",
        )
        if min(c["row_error_mm"], c["check_tolerance_mm"]) <= 0 or c["plane_tolerance_mm"] < 0:
            raise ValueError("Invalid plane or scan tolerances")
        for item in self.bars.values():
            vector(item["mark_offset_mm"], 2, "mark_offset_mm")
            if (
                not math.isfinite(item["z_mm"])
                or abs(item["z_mm"] - c["plane_z_mm"]) > c["plane_tolerance_mm"]
            ):
                raise ValueError("Level the bars and references within the calibrated plane tolerance")
        vector(
            [
                m[k]
                for k in (
                    "down_ms",
                    "up_ms",
                    "settle_ms",
                    "impact_lag_ms",
                    "sample_ms",
                    "travel_mm_s",
                    "clearance_mm",
                    "brake_gap_mm",
                    "frame_top_z_mm",
                )
            ],
            9,
            "motion",
        )
        if not (
            m["down_ms"] > 0
            and m["up_ms"] > 0
            and 0 < m["impact_lag_ms"] <= m["down_ms"] + m["up_ms"]
            and m["settle_ms"] >= 0
            and 10 <= m["sample_ms"] <= 50
            and m["travel_mm_s"] > 0
            and 0 < m["brake_gap_mm"] < m["clearance_mm"]
        ):
            raise ValueError("Check stroke timings, positive braking gap, clearance and travel speed")
        self.travel_z = (
            max(m["frame_top_z_mm"], *(b["z_mm"] for b in self.bars.values())) + m["clearance_mm"]
        )
        if self.park[2] < self.travel_z:
            raise ValueError("The park position must be at or above travel height")
        self.angles(self.park)

    def require_hardware(self):
        if self.name == "example" or self.data.get("hardware_calibrated") is not True:
            raise ValueError("Use a named, physically measured bench configuration before serial motion")

    def angles(self, xyz):
        """IK for the bottom of the undeflected spherical mallet head."""
        x, y, z = vector(xyz, 3, "target")
        a = self.arm
        radius = math.hypot(x, y)
        if radius < 1:
            raise ValueError("Target is on the base yaw axis")
        r = radius - a["shoulder_radial_mm"]
        h = z + a["head_radius_mm"] - a["shoulder_z_mm"]
        l1 = a["upper_mm"]
        dx = a["forearm_mm"] + a["tool_forward_mm"]
        dz = a["tool_up_mm"]
        l2 = math.hypot(dx, dz)
        cosine = (r * r + h * h - l1 * l1 - l2 * l2) / (2 * l1 * l2)
        if abs(cosine) > 1 + 1e-9:
            raise ValueError(f"Unreachable tip target {np.round(xyz, 1).tolist()} mm")
        bend = a["elbow_branch"] * math.acos(max(-1, min(1, cosine)))
        if abs(math.sin(bend)) < 0.08:
            raise ValueError("Target is too close to an elbow singularity")
        shoulder = math.atan2(h, r) - math.atan2(l2 * math.sin(bend), l1 + l2 * math.cos(bend))
        result = np.degrees([math.atan2(y, x), shoulder, bend - math.atan2(dz, dx)])
        self.pulses(result)
        return result

    def pulses(self, angles):
        return tuple(s.pulse(q) for s, q in zip(self.servos, angles, strict=True))

    def forward(self, angles):
        yaw, shoulder, elbow = np.radians(angles)
        a = self.arm
        t = shoulder + elbow
        dx, dz = a["forearm_mm"] + a["tool_forward_mm"], a["tool_up_mm"]
        r = (
            a["shoulder_radial_mm"]
            + a["upper_mm"] * math.cos(shoulder)
            + dx * math.cos(t)
            - dz * math.sin(t)
        )
        z = a["shoulder_z_mm"] + a["upper_mm"] * math.sin(shoulder) + dx * math.sin(t) + dz * math.cos(t)
        return np.array([r * math.cos(yaw), r * math.sin(yaw), z - a["head_radius_mm"]])
