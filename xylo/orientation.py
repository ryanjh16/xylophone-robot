"""Read the direction of the toy's painted row from the mounted elbow camera."""

from datetime import datetime, timezone
from pathlib import Path
from time import sleep

import cv2 as cv
import numpy as np

from .contact_camera import open_webcam
from .rig import save_json
from .vision import write_image


ROOT = Path(__file__).resolve().parents[1]
# The two red bars have overlapping hues. They provide one end cue.
PALETTE = ("purple", "dark blue", "light blue", "green", "yellow", "orange", "red")
HUES = ((116, 145), (101, 114), (77, 99), (38, 75), (19, 35), (5, 16))


def row_direction(frame):
    """Require adjacent color faces, comparable widths and a visible white rail."""
    hsv = cv.cvtColor(cv.resize(frame, (320, 180), interpolation=cv.INTER_AREA), cv.COLOR_BGR2HSV)
    hue, sat, val = cv.split(hsv)
    painted = (sat >= 70) & (val >= 60)
    labels = np.full(hue.shape, -1, np.int8)
    for i, (low, high) in enumerate(HUES):
        labels[painted & (hue >= low) & (hue <= high)] = i
    labels[painted & ((hue >= 161) | (hue <= 4))] = 6
    white = (sat < 49) & (val >= 160)
    votes = []
    # The row can sit near either edge when the elbow camera rolls during a survey.
    for y in range(12, labels.shape[0] - 12, 6):
        row = labels[y]
        edges = np.r_[0, np.flatnonzero(np.diff(row)) + 1, len(row)]
        bands = [(int(row[a]), a, b) for a, b in zip(edges[:-1], edges[1:])
                 if row[a] >= 0 and b - a >= 13]
        for (i, a, b), (j, c, d), (k, e, f) in zip(bands, bands[1:], bands[2:]):
            if j-i != k-j or abs(j-i) != 1 or max(c-b, e-d) > 14:
                continue
            if max(b-a, d-c, f-e) > 4 * min(b-a, d-c, f-e):
                continue
            xs = [(a+b)//2, (c+d)//2, (e+f)//2]
            if not (white[:y, xs].any(axis=0).all() or white[y+1:, xs].any(axis=0).all()):
                continue
            votes.append(("original" if i > j else "flipped", y, [PALETTE[n] for n in (i, j, k)]))
    directions = {v[0] for v in votes}
    if len(directions) != 1 or len({v[1] for v in votes}) < 3:
        return "unknown", []
    groups = [v[2] for v in votes]
    return votes[0][0], max(groups, key=groups.count)


def observe(read):
    """Confirm one direction across three fresh frames."""
    last, consecutive = "unknown", 0
    for _ in range(12):
        ok, frame = read()
        if not ok or frame is None:
            raise ValueError("The elbow camera stopped producing pictures.")
        direction, colors = row_direction(frame)
        consecutive = consecutive + 1 if direction == last else 1
        last = direction
        if direction != "unknown" and consecutive >= 3:
            return direction, colors, frame
    return "unknown", [], frame


def main():
    camera = open_webcam()
    try:
        direction, colors, frame = observe(camera.read)
    finally:
        camera.release()
    output = ROOT / "runs" / "orientation" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    write_image(output / "view.jpg", frame)
    save_json(output / "orientation.json", dict(orientation=direction, image_order=colors))
    print(f"Orientation: {direction}. Colors in image order: {', '.join(colors) or 'unresolved'}.")
    print(f"Saved camera check in {output}")
    if direction == "unknown":
        print("Support the arm with servo power off so its camera sees three adjacent bars and a white rail.")


def survey():
    """Read the row at the repaired hover and, if needed, one bar farther along."""
    from . import aim
    from .base_reference import open_port, play_frames
    from .keyboard import glide, play
    from .live_view import LiveView
    from .rig import read_json
    from .transport import identify

    taught = read_json(ROOT / "examples/physical/secured-bracket/dark-blue.json")
    park = taught["frames"][0][1:]
    # This base excursion and return were exercised with the secured bracket.
    other = [park[0] + 75, *park[1:]]
    output = ROOT / "runs" / "orientation" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cap = LiveView()
    observations = []
    try:
        print("Support the arm near the raised survey start. Leave external power OFF and USB connected.")
        if input("Press Enter to prepare the raised signal, or Q to quit: ").strip():
            return
        with open_port("COM3") as io:
            identify(io)
            play_frames(io, aim.CONFIG, [[0, *park], [200, *park]])
            print("Hover ready. Clear hands, turn on servo power and check clearance over both white rails.")
            if input("Type SCAN when the sideways path is clear: ").strip().upper() != "SCAN":
                return
            for index, pose in enumerate((park, other)):
                if index:
                    play(io, glide(park, other, 600), lambda: cap.running)
                    sleep(.65)
                cap.label("Reading color order at raised hover")
                direction, colors, frame = observe(cap.read)
                observations.append(dict(pose=pose, orientation=direction, image_order=colors))
                write_image(output / f"station-{index + 1}.jpg", frame)
                save_json(output / "survey.json", dict(stations=observations, orientation=direction))
                if direction != "unknown":
                    break
            if index:
                play(io, glide(other, park, 600), lambda: cap.running)
            print(f"Row orientation: {direction}. At raised start. Survey saved in {output}")
    finally:
        cap.release()


if __name__ == "__main__":
    main()
