"""Guide a lateral hover from the taught light-blue bar to dark blue."""

import cv2 as cv
import numpy as np

HUES = {"light blue": (74, 95), "dark blue": (97, 114)}


def matches_hover(frame, reference, color):
    """Compare the head and the playing face, including its height between rails."""
    lo, hi = HUES[color]
    def masks(image):
        small = cv.resize(image, (320, 180), interpolation=cv.INTER_AREA)
        hsv = cv.cvtColor(small[:, :195], cv.COLOR_BGR2HSV)
        head = cv.inRange(hsv[:, :70], (13, 85, 55), (37, 255, 255))
        bar = cv.inRange(hsv, (lo, 52, 35), (hi, 255, 255))
        return head > 0, bar > 0

    for live, saved in zip(masks(frame), masks(reference), strict=True):
        union = np.count_nonzero(live | saved)
        if union < 150 or np.count_nonzero(live & saved) < .68 * union:
            return False
    return True


def playing_edge(frame, color):
    """Right edge of the colored playing face across the middle of the elbow view."""
    h, w = frame.shape[:2]
    strip = frame[round(.44*h):round(.56*h), :round(.76*w)]
    hsv = cv.cvtColor(strip, cv.COLOR_BGR2HSV)
    hue_lo, hue_hi = HUES[color]
    mask = cv.inRange(hsv, (hue_lo, 52, 35), (hue_hi, 255, 255))
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, labels, stats, _ = cv.connectedComponentsWithStats(mask)
    if n < 2:
        raise ValueError(f"The camera cannot see {color} between the rails.")
    index = 1 + np.argmax(stats[1:, cv.CC_STAT_AREA])
    region = labels == index
    widths = region.sum(axis=1)
    rows = region[(widths > .065*w) & (widths < .42*w)]
    if len(rows) < .75 * len(region):
        raise ValueError(f"The {color} face is cropped, obscured, or outside the playing area.")
    edges = rows.shape[1] - 1 - np.argmax(rows[:, ::-1], axis=1)
    if np.ptp(np.percentile(edges, [10, 90])) > .085*w or np.median(edges) >= strip.shape[1]-3:
        raise ValueError(f"The camera cannot locate the right edge of {color}.")
    return float(np.median(edges))


def guide_dark_blue(start, reference, observe, move):
    """Measure local image motion after each step. Keep the striking joints raised."""
    goal = playing_edge(reference, "light blue")
    tolerance = .018 * reference.shape[1]
    pose = tuple(start)

    def sample():
        return float(np.median([playing_edge(observe(), "dark blue") for _ in range(3)]))

    edge = sample()
    gain = None
    for _ in range(9):
        error = edge - goal
        if abs(error) <= tolerance:
            return pose
        if gain is None:
            # Decreasing the base command carries the observed bar left in this elbow view.
            if error <= 0:
                raise ValueError("Dark blue is on the wrong side of the saved hover.")
            step = -16
        else:
            step = int(np.clip(round(-error / gain), -20, 20))
        target = (pose[0] + step, *pose[1:])
        if not start[0] - 110 <= target[0] <= start[0]:
            raise ValueError("The camera still sees an offset after one bar of travel.")
        move(pose, target)
        after = sample()
        gain = (after - edge) / step
        if not .4 < gain < 12 or abs(after-goal) >= abs(error):
            raise ValueError("The observed dark-blue edge did not approach its target. Holding here.")
        pose, edge = target, after
    raise ValueError("Dark blue is still outside the alignment tolerance.")
