"""Compare the elbow webcam view with the operator's light-blue contact image."""

import cv2 as cv
import numpy as np

def open_webcam():
    from cv2_enumerate_cameras import enumerate_cameras

    devices = [d for d in enumerate_cameras(cv.CAP_DSHOW) if d.name.lower() == "webcam 1080p"]
    if len(devices) != 1:
        raise ValueError("Connect the exercise webcam named webcam 1080P.")
    cap = cv.VideoCapture(devices[0].index, devices[0].backend)
    cap.set(cv.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        cap.release()
        raise ValueError("The elbow webcam is busy or disconnected.")
    return cap


def fresh_frame(cap, discard=7):
    # Flush once after a move. Subsequent samples use consecutive new frames.
    for _ in range(discard + 1):
        ok, frame = cap.read()
        if not ok:
            raise ValueError("The elbow webcam lost its picture.")
    return frame


def mallet_circle(frame):
    """Fit the visible outer rim, including when the head crosses an image edge."""
    small = cv.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv.INTER_AREA)
    hsv = cv.cvtColor(small, cv.COLOR_BGR2HSV)
    yellow = cv.cvtColor(small, cv.COLOR_BGR2LAB)[:, :, 2]
    yellow = cv.GaussianBlur(yellow, (5, 5), 1.3)
    height, width = yellow.shape
    circles = cv.HoughCircles(yellow, cv.HOUGH_GRADIENT, dp=1, minDist=width*0.035,
                              param1=45, param2=22, minRadius=round(width*0.04),
                              maxRadius=round(width*0.28))
    angles = np.linspace(0, 2*np.pi, 96, endpoint=False)
    directions = np.column_stack((np.cos(angles), np.sin(angles)))
    candidates = []
    for cx, cy, radius in ([] if circles is None else circles[0]):
        center = np.array([cx, cy])
        # Follow rays across the rim. Discard rays leaving the camera image.
        # A real yellow head has yellow pixels inside and a drop in yellow
        # chroma across its outer edge, even when a highlight crosses its face.
        radii = np.arange(round(0.80*radius), round(1.19*radius) + 1)
        rays = (center + directions[:, None] * radii[None, :, None]).astype(np.float32)
        visible = ((rays >= 1) & (rays < [width-1, height-1])).all(axis=(1, 2))
        if visible.sum() < len(directions) // 3:
            continue
        rays = rays[visible]
        x, y = rays[:, 0].round().astype(int).T
        hue, saturation, _ = hsv[y, x].T
        profiles = cv.remap(yellow, rays[:, :, 0], rays[:, :, 1], cv.INTER_LINEAR).astype(float)
        valid = ((hue >= 13) & (hue <= 37) & (saturation > 80)
                 & ((profiles[:, 0] - profiles[:, -1]) > 10))
        if valid.mean() < 0.82:
            continue
        # The strongest outward color change is on the silhouette.
        strengths = profiles[valid, :-2] - profiles[valid, 2:]
        edge = 1 + np.argmax(strengths, axis=1)
        points = rays[valid][np.arange(len(edge)), edge].astype(float)
        offsets = np.linalg.norm(points - center, axis=1) - radius
        consensus = abs(offsets - np.median(offsets)) <= 0.10*radius
        if consensus.sum() < 0.60*len(points):
            continue
        points = points[consensus]
        angles_seen = np.sort(np.mod(np.arctan2(points[:, 1]-cy, points[:, 0]-cx), 2*np.pi))
        if np.diff(angles_seen, append=angles_seen[0]+2*np.pi).max() > 1.5*np.pi:
            continue
        x, y = points.T
        fx, fy, k = np.linalg.lstsq(np.column_stack((2*x, 2*y, np.ones(len(x)))),
                                    x*x + y*y, rcond=None)[0]
        fitted = np.sqrt(max(0, k + fx*fx + fy*fy))
        residual = np.median(abs(np.hypot(x-fx, y-fy) - fitted))
        if residual <= 0.045*radius and np.hypot(fx-cx, fy-cy) <= 0.20*radius and abs(fitted-radius) <= 0.20*radius:
            candidates.append(np.array([fx, fy, fitted]))
    if len(candidates) != 1:
        raise ValueError("Cannot distinguish a single round yellow mallet head in this view.")
    return 2 * candidates[0]

def bar_landmarks(hsv):
    """Track the playing face at the upper rail and the blue end beyond it."""
    mask = cv.inRange(hsv, (93, 40, 30), (121, 255, 255))
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv.contourArea, reverse=True)
    if not contours or cv.contourArea(contours[0]) < 0.01 * mask.size:
        raise ValueError("Cannot see the dark-blue playing face beside light blue.")

    hull = cv.convexHull(contours[0])
    polygon = cv.approxPolyDP(hull, 0.014 * cv.arcLength(hull, True), True)[:, 0]
    # With this elbow mount the upper rail crosses the dark-blue face from
    # left to right. The lower rail can be completely outside the image.
    left, right = sorted(polygon[np.argsort(polygon[:, 1])[:2]], key=lambda p: p[0])
    height, width = mask.shape
    corners = np.array([left, right])
    if np.any(corners < 3) or np.any(corners >= [width-3, height-3]):
        raise ValueError("The upper rail cuts across the edge of the picture. Its two dark-blue corners must be visible.")
    edge = right - left
    span = np.linalg.norm(edge)
    if not (0.06*width < span < 0.5*width and abs(edge[1]) < 0.7*edge[0]):
        raise ValueError("Cannot distinguish both corners of dark blue at the upper white rail.")
    along = edge / span
    outward = np.array([along[1], -along[0]])
    ends = []
    for contour in contours[1:]:
        if not 0.009*span**2 < cv.contourArea(contour) < 0.14*span**2:
            continue
        x, y, w, h = cv.boundingRect(contour)
        if x < 2 or y < 2 or x+w >= width-1 or y+h >= height-1:
            continue
        moments = cv.moments(contour)
        center = np.array([moments["m10"], moments["m01"]]) / moments["m00"]
        offset = (center - left) / span
        if not (0.1 < offset @ along < 0.9 and 0.15 < offset @ outward < 0.7):
            continue
        samples = center + np.linspace(0.18, 0.85, 17)[:, None] * ((left+right)/2 - center)
        sx, sy = samples.round().astype(int).T
        rail = hsv[sy, sx]
        if np.mean((rail[:, 1] < 100) & (rail[:, 2] > 140)) >= 0.65:
            ends.append(center)
    if len(ends) != 1:
        raise ValueError("Cannot identify the blue end and the white rail separating it from the playing face.")
    return np.array([left, right, ends[0]])


class ContactView:
    def __init__(self, reference):
        self.shape = reference.shape
        self.goal = self.observe(reference)

    def observe(self, frame):
        if frame.shape != self.shape:
            raise ValueError("Use the same webcam resolution as the contact picture.")
        hsv = cv.cvtColor(frame, cv.COLOR_BGR2HSV)
        points = bar_landmarks(hsv)
        return np.r_[points.ravel(), mallet_circle(frame)]

def correction(response, error):
    """Fit three measured joint nudges to the observed pixel error."""
    singular = np.linalg.svd(response, compute_uv=False)
    if singular[-1] < 3 or singular[0] / singular[-1] > 35:
        raise ValueError("The camera could not distinguish all three joint movements.")
    factors = np.linalg.lstsq(response, error, rcond=None)[0]
    residual = np.linalg.norm(response @ factors - error)
    if residual > max(10, 0.48 * np.linalg.norm(error)):
        raise ValueError("The three measured movements do not explain this view. Recheck the camera mount.")
    return factors
