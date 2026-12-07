"""Map a single instrument plane into robot coordinates with base-fixed fiducials."""

from pathlib import Path

import cv2 as cv
import numpy as np

from .rig import vector


def dictionary():
    return cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)


def load_image(path=None, camera=0):
    if path is not None:
        frame = cv.imread(str(path))
        if frame is None:
            raise ValueError(f"Cannot open image {path}")
        return frame
    cap = cv.VideoCapture(camera)
    try:
        if not cap.isOpened():
            raise ValueError(f"Cannot open camera {camera}")
        cap.set(cv.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv.CAP_PROP_FRAME_HEIGHT, 720)
        for _ in range(8):
            ok, frame = cap.read()
        if not ok or frame is None:
            raise ValueError("Camera returned no frame")
        return frame
    finally:
        cap.release()


def write_image(path, frame):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv.imwrite(str(path), frame):
        raise ValueError(f"Cannot save image {path}")


def map_points(matrix, points):
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    hom = np.column_stack((points, np.ones(len(points)))) @ np.asarray(matrix).T
    if np.any(abs(hom[:, 2]) < 1e-9):
        raise ValueError("Projection leaves the calibrated plane")
    return hom[:, :2] / hom[:, 2:3]


def markers(frame):
    params = cv.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
    corners, ids, _ = cv.aruco.ArucoDetector(dictionary(), params).detectMarkers(frame)
    found = {}
    for tag, corner in zip([] if ids is None else ids.flat, corners):
        tag = int(tag)
        if tag in found:
            raise ValueError(f"Two copies of marker {tag} are visible")
        pts = np.column_stack((corner.reshape(4, 2), np.ones(4)))
        intersection = np.cross(np.cross(pts[0], pts[2]), np.cross(pts[1], pts[3]))
        found[tag] = intersection[:2] / intersection[2]
    return found


def require_markers(found, ids):
    missing = sorted(set(ids) - found.keys())
    if missing:
        raise ValueError(f"Missing marker IDs {missing}. Park the arm and expose all reference marks")


def calibrate(rig, frame):
    found = markers(frame)
    require_markers(found, range(5))
    uv = np.float32([found[i] for i in range(4)])
    xy = np.float32(rig.camera["reference_xy_mm"])
    if not all(cv.isContourConvex(p.reshape(-1, 1, 2)) for p in (uv, xy[:4])):
        raise ValueError("Reference IDs 0 through 3 must trace the perimeter in order")
    if abs(cv.contourArea(uv)) < 1000 or abs(cv.contourArea(xy[:4])) < 100:
        raise ValueError("Reference points do not span a usable area")
    matrix = cv.getPerspectiveTransform(uv, xy[:4])
    check = map_points(matrix, [found[4]])[0]
    error = float(np.linalg.norm(check - xy[4]))
    if error > rig.camera["check_tolerance_mm"]:
        raise ValueError(f"Independent marker 4 error is {error:.2f} mm; check its measured position")
    return {
        "rig_id": rig.name,
        "size_px": [frame.shape[1], frame.shape[0]],
        "H": matrix.tolist(),
        "reference_xy_mm": rig.camera["reference_xy_mm"],
        "plane_z_mm": rig.camera["plane_z_mm"],
        "check_error_mm": round(error, 3),
    }


def verify_frame(rig, frame, calibration, found):
    if (
        calibration["rig_id"] != rig.name
        or calibration["size_px"] != [frame.shape[1], frame.shape[0]]
        or calibration["reference_xy_mm"] != rig.camera["reference_xy_mm"]
        or calibration["plane_z_mm"] != rig.camera["plane_z_mm"]
    ):
        raise ValueError("Camera calibration differs from this rig, plane or resolution; recalibrate")
    require_markers(found, [0, 1, 2, 3, 4, rig.camera["low_marker_id"]])
    matrix = np.asarray(calibration["H"], dtype=float)
    errors = np.linalg.norm(
        map_points(matrix, [found[i] for i in range(5)]) - np.asarray(rig.camera["reference_xy_mm"]), axis=1
    )
    if not np.isfinite(errors).all() or max(errors) > rig.camera["check_tolerance_mm"]:
        raise ValueError("Base reference positions changed; refix the camera and recalibrate")
    return matrix


def color_mask(rig, frame):
    c = rig.camera
    hsv = cv.cvtColor(frame, cv.COLOR_BGR2HSV)
    return cv.inRange(hsv, np.uint8(c["hsv_low"]), np.uint8(c["hsv_high"]))


def find_centers(rig, frame, matrix, found):
    c = rig.camera
    mask = color_mask(rig, frame)
    roi = np.zeros(mask.shape, dtype=np.uint8)
    cv.fillConvexPoly(roi, np.int32([found[i] for i in range(4)]), 255)
    mask = cv.bitwise_and(mask, roi)
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), dtype=np.uint8))
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    centers = []
    for contour in contours:
        if cv.contourArea(contour) < 12:
            continue
        world = np.float32(map_points(matrix, contour.reshape(-1, 2))).reshape(-1, 1, 2)
        short, long = sorted(cv.minAreaRect(world)[1])
        if not (
            c["short_side_mm"][0] <= short <= c["short_side_mm"][1]
            and c["long_side_mm"][0] <= long <= c["long_side_mm"][1]
        ):
            continue
        mom = cv.moments(world)
        if mom["m00"] < 0.55 * short * long:
            continue
        centers.append([mom["m10"] / mom["m00"], mom["m01"] / mom["m00"]])
    if len(centers) != len(rig.notes):
        raise ValueError(
            f"Found {len(centers)} candidate bars, expected {len(rig.notes)}. Check lighting, mask and dimensions"
        )
    return np.asarray(centers)


def scan(rig, frame, calibration):
    found = markers(frame)
    matrix = verify_frame(rig, frame, calibration, found)
    centers = find_centers(rig, frame, matrix, found)
    middle = np.mean(centers, axis=0)
    _, _, axes = np.linalg.svd(centers - middle, full_matrices=False)
    axis = axes[0]
    low = map_points(matrix, [found[rig.camera["low_marker_id"]]])[0]
    if np.dot(low - middle, axis) > 0:
        axis = -axis
    along = (centers - middle) @ axis
    normal = np.array([-axis[1], axis[0]])
    across = (centers - middle) @ normal
    if max(abs(across)) > rig.camera["row_error_mm"]:
        raise ValueError("Candidate centers do not form the configured single row")
    order = np.argsort(along)
    pitch = np.diff(along[order])
    lo, hi = rig.camera["pitch_mm"]
    if np.min(pitch) < lo or np.max(pitch) > hi:
        raise ValueError("Bar spacing falls outside the measured range")
    if np.dot(low - middle, axis) > along[order[0]] + 0.5 * np.min(pitch):
        raise ValueError("The low-end marker must be beside or beyond the first bar")
    overlay = frame.copy()
    targets = {}
    hull = np.float32(rig.camera["reference_xy_mm"][:4])
    for note, index in zip(rig.notes, order, strict=True):
        center = centers[index].copy()
        b = rig.bars[note]
        if rig.camera["mode"] == "dots":
            offset = vector(b["mark_offset_mm"], 2, "mark offset")
            center += offset[0] * axis + offset[1] * normal
        if cv.pointPolygonTest(hull, tuple(float(v) for v in center), False) <= 0:
            raise ValueError(f"{note} falls outside the calibrated region")
        target = [round(float(v), 3) for v in center] + [b["z_mm"]]
        rig.angles([*target[:2], rig.travel_z])
        rig.angles([*target[:2], target[2] + rig.motion["brake_gap_mm"]])
        targets[note] = target
        uv = tuple(np.rint(map_points(np.linalg.inv(matrix), [center])[0]).astype(int).tolist())
        cv.drawMarker(overlay, uv, (255, 255, 255), cv.MARKER_CROSS, 19, 2)
        cv.putText(
            overlay,
            note,
            (uv[0] - 12, uv[1] - 13),
            cv.FONT_HERSHEY_SIMPLEX,
            0.56,
            (20, 20, 20),
            4,
            cv.LINE_AA,
        )
        cv.putText(
            overlay,
            note,
            (uv[0] - 12, uv[1] - 13),
            cv.FONT_HERSHEY_SIMPLEX,
            0.56,
            (255, 255, 255),
            1,
            cv.LINE_AA,
        )
    return {"valid": True, "rig_id": rig.name, "targets_mm": targets}, overlay


def printable_markers(path, low_id=23):
    tiles = []
    for tag in [0, 1, 2, 3, 4, low_id]:
        bits = cv.aruco.generateImageMarker(dictionary(), tag, 6)
        pixels = "".join(
            f'<rect x="{x + 1}" y="{y + 1}" width="1" height="1"/>'
            for y in range(6)
            for x in range(6)
            if bits[y, x] == 0
        )
        label = "Check point" if tag == 4 else ("Low-note end" if tag == low_id else "Base reference")
        tiles.append(
            f'<figure><svg viewBox="0 0 8 8" shape-rendering="crispEdges"><rect width="8" height="8" fill="white"/>{pixels}</svg><figcaption>{label} {tag}</figcaption></figure>'
        )
    html = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Xylophone camera markers</title>
<style>body{font:12pt system-ui;margin:14mm;color:#171717} main{display:grid;grid-template-columns:repeat(3,48mm);gap:4mm}
figure{margin:0;padding:4mm;text-align:center;border:1px dashed #888;break-inside:avoid}svg{width:24mm;height:24mm}
p{max-width:155mm}.rule{width:50mm;border-top:1mm solid black} @page{margin:8mm}</style>
<h1>Xylophone camera markers</h1><p>Print at 100%. The black square is 18 mm wide.
Keep the white border when cutting. Fix markers 0–3 around the robot workspace in perimeter order.
Place 4 at an independent measured point. Put the low-note marker on the instrument frame.
Place all marker faces level with the tops of the bars.</p><main>"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        html
        + "".join(tiles)
        + '</main><p>Check this 50 mm scale with a ruler.</p><div class="rule"></div></html>',
        encoding="utf-8",
    )
