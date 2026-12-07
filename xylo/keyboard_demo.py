"""Replay the mapped physical keyboard with elbow-camera hover checks."""

from datetime import datetime, timezone
from pathlib import Path
from time import sleep

import cv2 as cv
import numpy as np

from . import aim
from .base_reference import open_port, play_frames
from .contact_camera import mallet_circle
from .keyboard import COLORS, glide, make_performance, play
from .live_view import LiveView
from .motion import read_score
from .orientation import observe
from .rig import read_json, save_json
from .transport import identify
from .vision import load_image, write_image


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "examples" / "physical" / "keyboard"


def score_for(mode):
    if mode == "DARK":
        return [("dark blue", 1)]
    if mode == "SCALE":
        return [(color, 1) for color in (*COLORS, *COLORS[-2::-1])]
    if mode == "TRIO":
        return [(color, 1) for color in COLORS[1:4]]
    if mode != "SONG":
        raise ValueError("Choose DARK, SCALE, TRIO, or SONG.")
    # The score uses scale degrees. The toy's absolute tuning is independent.
    degree = dict(zip(("C5","D5","E5","F5","G5","A5","B5","C6"), COLORS, strict=True))
    return [(degree[n], beats) for n,beats in read_score(ROOT / "songs" / "hot-cross-buns-quarters.csv", None)]


def matches_scene(frame, reference):
    """Register nearby color boundaries and rails against this bar's saved view."""
    def thumbnail(image):
        small = cv.resize(image, (160,90), interpolation=cv.INTER_AREA)
        return cv.cvtColor(small, cv.COLOR_BGR2Lab).astype(np.float32)

    current, saved = thumbnail(frame), thumbnail(reference)
    patch = saved[30:72, 12:103]
    search = current[21:81, 2:113]
    scores = cv.matchTemplate(search, patch, cv.TM_CCOEFF_NORMED)
    _,score,_,(x,y) = cv.minMaxLoc(scores)
    aligned = search[y:y+patch.shape[0], x:x+patch.shape[1]]
    chroma_error = np.linalg.norm(aligned[:,:,1:] - patch[:,:,1:], axis=2)
    return score > .68 and np.quantile(chroma_error,.75) < 28


def head_in_reference(frame):
    """Fit the visible yellow rim at the left edge of the elbow-camera view."""
    height, width = frame.shape[:2]
    region = frame[:, :round(.30 * width)]
    hsv = cv.cvtColor(region, cv.COLOR_BGR2HSV)
    mask = cv.inRange(hsv, (15, 85, 60), (39, 255, 255))
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE)
    for contour in sorted(contours, key=cv.contourArea, reverse=True):
        if cv.contourArea(contour) < .014 * width * height:
            break
        x, y = contour[:, 0, :].astype(float).T
        keep = (x > 2) & (x < region.shape[1]-3) & (y > 2) & (y < height-3)
        x, y = x[keep], y[keep]
        if len(x) < 30:
            continue
        cx, cy, c = np.linalg.lstsq(np.column_stack((2*x, 2*y, np.ones_like(x))), x*x + y*y, rcond=None)[0]
        radius = np.sqrt(max(0, c + cx*cx + cy*cy))
        if (.085 * width <= radius <= .16 * width and 0 <= cx <= .17*width
                and np.quantile(abs(np.hypot(x-cx, y-cy) - radius), .8) < .07*radius):
            return np.array([cx, cy, radius])
    try:
        return mallet_circle(frame)
    except ValueError:
        # On some warm-colored bars the head and bar merge in the saved view.
        return None


def matches_head(frame, expected):
    if expected is None:
        return True
    actual = head_in_reference(frame)
    if actual is None:
        return False
    radius = expected[2]
    return (np.linalg.norm(actual[:2] - expected[:2]) <= .30 * radius
            and abs(actual[2] - radius) <= .12 * radius)


def verify_hover(cap, color, accepts, run_dir):
    matched = 0
    for _ in range(8):
        _, frame = cap.read()
        if accepts(frame):
            matched += 1
            if matched == 3:
                return
        else:
            matched = 0
    write_image(run_dir / "unmatched.jpg", frame)
    raise ValueError(f"The camera could not verify the raised pose over {color}. Motion stopped.")


def main(mode):
    if mode == "DARK":
        profile = PROFILE.parent / "secured-bracket"
        start = "dark blue"
        notes = {start: read_json(profile / "dark-blue.json")}
    else:
        profile = PROFILE
        start = "light blue"
        notes = read_json(profile / "notes.json")["notes"]
    score = score_for(mode)
    value = input("Tempo in BPM (Enter uses 60): ").strip()
    bpm = float(value or "60")
    frames = make_performance(notes, score, bpm)
    reference = {color:load_image(profile / n["hover_image"]) for color,n in notes.items()}
    heads = {color: head_in_reference(image) for color, image in reference.items()}
    cap = LiveView(reference[start], f"Saved {start} hover")
    run_dir = ROOT / "runs" / "keyboard-play" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    pose = notes[start]["frames"][0][1:]
    def verify(color):
        def accepts(frame):
            return matches_scene(frame, reference[color]) and matches_head(frame, heads[color])
        verify_hover(cap, color, accepts, run_dir)
    try:
        print(f"Keep USB connected and external servo power OFF. Support the arm near its raised {start} pose.")
        if input("When supported, press Enter to prepare the hover, or Q to end: ").strip():
            return
        direction, _, _ = observe(cap.read)
        if direction == "flipped":
            raise ValueError("Flipped row detected. This stroke map was taught in the original orientation.")
        with open_port("COM3") as io:
            identify(io)
            play_frames(io,aim.CONFIG,[(0,*pose),(200,*pose)])
            print("Hover signal ready. Clear hands and switch servo power ON. Wait for clearance over the rails.")
            if input("Type PLAY to check the raised route and play: ").strip().upper() != "PLAY":
                return
            direction, _, _ = observe(cap.read)
            if direction == "flipped" or (direction == "unknown" and mode != "DARK"):
                raise ValueError(f"Row orientation is {direction}. The original score requires a verified layout.")
            verify(start)
            def travel(color):
                nonlocal pose
                target = notes[color]["frames"][0][1:]
                if pose != target:
                    duration = max(450, round(6.6 * max(abs(a-b) for a,b in zip(pose,target,strict=True))))
                    play(io, glide(pose,target,duration), lambda:cap.running)
                    pose = target
                    sleep(.55)
                verify(color)
            # Follow the taught row to verify each used bar while raised, including the ends.
            for color in COLORS:
                if any(c == color for c,_ in score):
                    cap.label(f"Checking raised hover over {color}")
                    travel(color)
            travel(score[0][0])
            cap.label(f"{mode} at {bpm:g} BPM")
            play(io,frames,lambda:cap.running)
            pose = list(frames[-1][1:])
            result = dict(score=score,bpm=bpm,frames=frames,controller_status="completed",observation=None)
            save_json(run_dir/"result.json",result)
            travel(start)
            result["observation"] = input(f"At the {start} hover. What did you hear? ").strip() or None
            save_json(run_dir/"result.json",result)
    finally:
        cap.release()
