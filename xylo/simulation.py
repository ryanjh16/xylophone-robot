"""An explicit synthetic tabletop fixture for exercising the real perception and planner."""

from pathlib import Path

import cv2 as cv
import numpy as np

from .motion import Planner, read_score, write_plan
from .rig import Rig, read_json, save_json
from .vision import calibrate, dictionary, map_points, scan, write_image

ROOT = Path(__file__).resolve().parent.parent


def fixture(rig, offset=(0, 0), angle_deg=0, omit=None):
    world_corners = np.float32(rig.camera["reference_xy_mm"][:4])
    pixels = np.float32([[875, 460], [78, 445], [102, 63], [853, 78]])
    world_to_img = cv.getPerspectiveTransform(world_corners, pixels)
    frame = np.full((540, 960, 3), [49, 51, 53], np.uint8)
    angle = np.radians(angle_deg)
    rot = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    origin = np.array([164.0, 0.0]) + offset

    def local(points):
        return np.asarray(points, dtype=float) @ rot.T + origin

    def polygon(world, bgr):
        uv = np.int32(np.rint(map_points(world_to_img, world)))
        cv.fillConvexPoly(frame, uv, bgr, cv.LINE_AA)

    def tag(tag_id, world):
        bitmap = np.full((96, 96), 255, np.uint8)
        bitmap[12:84, 12:84] = cv.aruco.generateImageMarker(dictionary(), tag_id, 72)
        dest = np.float32(map_points(world_to_img, world))
        transform = cv.getPerspectiveTransform(np.float32([[0, 0], [95, 0], [95, 95], [0, 95]]), dest)
        image = cv.warpPerspective(bitmap, transform, (960, 540), flags=cv.INTER_NEAREST)
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv.fillConvexPoly(mask, np.int32(np.rint(dest)), 255)
        frame[mask > 0] = cv.cvtColor(image, cv.COLOR_GRAY2BGR)[mask > 0]

    tag_quad = np.array([[10, 10], [10, -10], [-10, -10], [-10, 10]], dtype=float)
    polygon(local([[-41, -91], [41, -91], [30, 91], [-30, 91]]), (123, 132, 144))
    truth = {}
    for i, note in enumerate(rig.notes):
        y = (i - (len(rig.notes) - 1) / 2) * 22
        half = 36 - 2 * i
        center = local([[0, y]])[0]
        truth[note] = [*center, rig.bars[note]["z_mm"]]
        if note == omit:
            continue
        if rig.camera["mode"] == "dots":
            delta = rig.bars[note]["mark_offset_mm"]
            # Row +axis points along local +Y. Its positive normal points along -X.
            xdot, ydot = delta[1], y - delta[0]
            polygon(
                local(
                    [[xdot - 3, ydot - 3], [xdot + 3, ydot - 3], [xdot + 3, ydot + 3], [xdot - 3, ydot + 3]]
                ),
                (40, 220, 40),
            )
        else:
            hsv = np.uint8([[[[1, 13, 26, 52, 80, 104, 133, 159][i % 8], 214, 231]]])
            color = cv.cvtColor(hsv, cv.COLOR_HSV2BGR)[0, 0].tolist()
            polygon(local([[-half, y - 7.5], [half, y - 7.5], [half, y + 7.5], [-half, y + 7.5]]), color)
    for i, xy in enumerate(rig.camera["reference_xy_mm"]):
        tag(i, tag_quad + xy)
    tag(rig.camera["low_marker_id"], local(tag_quad + [0, -102]))
    return frame, truth


def run_demo(out, bpm=90):
    out = Path(out)
    rig = Rig(read_json(ROOT / "config/example.json"))
    base_frame, _ = fixture(rig)
    calibration = calibrate(rig, base_frame)
    save_json(out / "calibration.json", calibration)
    summary = {"evidence": "Synthetic camera images and geometric motion only", "placements": []}
    for index, (offset, angle) in enumerate([((0, 0), 0), ((5, -4), 7), ((-6, 3), -8)], 1):
        frame, truth = fixture(rig, offset, angle)
        mapped, annotated = scan(rig, frame, calibration)
        errors = [
            np.linalg.norm(np.asarray(mapped["targets_mm"][n])[:2] - np.asarray(truth[n])[:2])
            for n in rig.notes
        ]
        summary["placements"].append(
            {
                "index": index,
                "angle_deg": angle,
                "offset_mm": offset,
                "notes": len(errors),
                "max_center_error_mm": round(float(max(errors)), 3),
            }
        )
    write_image(out / "camera.png", frame)
    cv.putText(
        annotated,
        "SIMULATED CAMERA",
        (20, 32),
        cv.FONT_HERSHEY_SIMPLEX,
        0.72,
        (245, 245, 245),
        1,
        cv.LINE_AA,
    )
    write_image(out / "detected-bars.png", annotated)
    save_json(out / "scan.json", mapped)
    planner = Planner(rig)
    score = read_score(ROOT / "songs/hot-cross-buns-quarters.csv", rig)
    plan = planner.build(mapped["targets_mm"], score, bpm)
    write_plan(out, plan)
    summary.update(
        {
            "note_events": len(plan["cues"]),
            "frames": len(plan["frames"]),
            "planned_bpm": plan["bpm"],
            "trajectory_ms": plan["duration_ms"],
        }
    )
    save_json(out / "results.json", summary)
    from .viewer import write_viewer

    write_viewer(out / "preview.html", rig, mapped["targets_mm"], plan, synthetic=True)
    return summary
