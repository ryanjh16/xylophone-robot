"""Replay the physical strikes taught with the row turned 180 degrees."""

from datetime import datetime, timezone
from time import sleep

import cv2 as cv
import numpy as np

from . import aim
from .base_reference import open_port, play_frames
from .keyboard import COLORS, glide, make_performance, play
from .keyboard_demo import ROOT, head_in_reference, matches_head, matches_scene, verify_hover
from .live_view import LiveView
from .orientation import observe
from .rig import read_json, save_json
from .transport import identify
from .vision import load_image, write_image


PROFILE = ROOT / "examples/physical/flipped-orange"
YELLOW_PROFILE = ROOT / "examples/physical/flipped-yellow"
SCALE_PROFILE = ROOT / "examples/physical/flipped-scale"


def orange_edge(image, *, beside_yellow=False):
    """Use orange's right edge for orange, or its shared boundary for yellow."""
    small = cv.resize(image, (400, 225), interpolation=cv.INTER_AREA)
    hsv = cv.cvtColor(small, cv.COLOR_BGR2HSV)
    mask = cv.inRange(hsv, (5, 75, 50), (16, 255, 255))
    yellow = cv.inRange(hsv, (19, 65, 50), (35, 255, 255)) if beside_yellow else None
    edges = []
    for y in range(167, 193):
        row = mask[y, :265]
        bounds = np.flatnonzero(np.diff(np.r_[False, row > 0, False]))
        spans = [(a, b) for a, b in bounds.reshape(-1, 2) if b-a >= 12]
        if spans:
            start, end = max(spans, key=lambda span: span[1]-span[0])
            if beside_yellow:
                # Below the head, require the painted yellow face beside orange.
                if start >= 25 and np.count_nonzero(yellow[y, start-25:start-5]) >= 12:
                    edges.append(start)
            elif 3 < end-1 < len(row)-2:
                edges.append(end-1)
    if len(edges) >= 15 and np.ptp(edges) <= 36:
        return float(np.median(edges))
    return None


def play_full_scale(io, camera, travel, output):
    take = read_json(SCALE_PROFILE / "center-trim-pass.json")
    order = take["order"]
    score = [(color, 1) for color in order]
    frames = make_performance(take["notes"], score, take["bpm"])
    if order != list(reversed(COLORS)) or frames != take["frames"]:
        raise ValueError("The scale calibration differs from the recorded eight-note take.")
    reference = load_image(SCALE_PROFILE / "dark-red-firmer-hover.jpg")
    head = head_in_reference(reference)
    for color in ("orange", "red", "dark red"):
        travel(take["notes"][color]["frames"][0][1:])
    verify_hover(camera, "dark red",
                 lambda frame: matches_scene(frame, reference) and matches_head(frame, head),
                 output)
    play(io, frames, lambda: camera.running)
    save_json(output / "result.json", dict(orientation="flipped", controller_status="completed",
                                          order=order, bpm=take["bpm"], frames=frames))
    return frames[-1][1:]


def main(with_yellow=False, *, full_scale=False):
    note = read_json(PROFILE / "orange-01.json")
    route, stroke = note["route"], note["frames"]
    reference = load_image(PROFILE / note["hover_image"])
    head, edge = head_in_reference(reference), orange_edge(reference)
    if head is None or edge is None or route[-1] != stroke[0][1:]:
        raise ValueError("Incomplete flipped-orange calibration.")
    mode = "orange-yellow" if with_yellow else "flipped-orange"
    if full_scale:
        mode = "flipped-scale"
    output = ROOT / "runs" / mode / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    frames = stroke
    if with_yellow:
        yellow = read_json(YELLOW_PROFILE / "yellow-from-orange.json")
        yellow_view = load_image(YELLOW_PROFILE / yellow["hover_image"])
        centered_view = load_image(YELLOW_PROFILE / "yellow-hover.jpg")
        yellow_edge = orange_edge(centered_view, beside_yellow=True)
        if yellow_edge is None or yellow["frames"][0][2:] != stroke[0][2:]:
            raise ValueError("Incomplete calibration for the raised approach to yellow.")
        score = [("orange", 1), ("yellow", 1)]
        frames = make_performance({"orange": note, "yellow": yellow}, score, 60)

        def centered_on_yellow(frame):
            x = orange_edge(frame, beside_yellow=True)
            return x is not None and abs(x-yellow_edge) <= 12 and matches_scene(frame, yellow_view)

    def centered(frame):
        x = orange_edge(frame)
        return (x is not None and abs(x-edge) <= 10 and matches_scene(frame, reference)
                and matches_head(frame, head))

    camera = LiveView(reference, "Taught orange hover")
    pose = route[0]
    try:
        print("Leave the xylophone flipped. USB connected, external servo power OFF.")
        if input("Support the arm at the raised survey start. Enter to prepare or Q to quit: ").strip():
            return
        with open_port("COM3") as io:
            identify(io)
            play_frames(io, aim.CONFIG, [[0, *pose], [200, *pose]])
            print("Hover ready. Clear hands, turn on servo power and check the path above both rails.")
            action = "play orange then yellow" if with_yellow else "tap orange once"
            if full_scale:
                action = "play all eight notes from dark red through purple at 48 BPM"
            if input(f"Type PLAY to scan and {action}: ").strip().upper() != "PLAY":
                return

            def travel(target):
                nonlocal pose
                distance = max(abs(a-b) for a, b in zip(pose, target, strict=True))
                play(io, glide(pose, target, max(450, 8*distance)), lambda: camera.running)
                pose = target
                sleep(.65)

            for index, target in enumerate(route[1:], 1):
                travel(target)
                if index == note["survey_index"]:
                    direction, colors, frame = observe(camera.read)
                    save_json(output / "survey.json", dict(orientation=direction, colors=colors, pose=pose))
                    write_image(output / "survey.jpg", frame)
                    if direction != "flipped":
                        raise ValueError(f"This take requires the flipped row. Camera read {direction}.")
            verify_hover(camera, "orange", centered, output)
            if full_scale:
                pose = play_full_scale(io, camera, travel, output)
                travel([pose[0], *route[0][1:]])
                travel(route[0])
                print("Eight-note scale finished. At the raised survey start.")
                return
            if with_yellow:
                # Approach from orange at playing speed so backlash loads in the same direction.
                raised = [[dt, base, *pose[1:]] for dt, base, _, _ in frames]
                play(io, raised, lambda: camera.running)
                pose = raised[-1][1:]
                verify_hover(camera, "yellow", centered_on_yellow, output)
                travel(route[-1])
                verify_hover(camera, "orange", centered, output)
            play(io, frames, lambda: camera.running)
            pose = frames[-1][1:]
            result = dict(orientation="flipped", controller_status="completed", frames=frames)
            if with_yellow:
                result.update(score=score, bpm=60)
            else:
                result["color"] = "orange"
            save_json(output / "result.json", result)
            travel(route[0])
            print("Playback finished. At the raised survey start.")
    finally:
        camera.release()
