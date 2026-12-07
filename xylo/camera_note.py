"""Teach three small camera responses and approach one measured contact pose."""

from datetime import datetime, timezone
from pathlib import Path
from time import sleep

import cv2 as cv
import numpy as np

from . import aim
from .base_reference import open_port, play_frames
from .contact_camera import ContactView, correction, fresh_frame, open_webcam
from .live_view import LiveView
from .neighbor import guide_dark_blue, matches_hover
from .rig import read_json, save_json
from .transport import identify
from .vision import load_image, write_image


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "bench" / "light-blue-contact.png"
if not REFERENCE.exists():
    REFERENCE = ROOT / "examples" / "physical" / "light-blue" / "contact.png"
SAVED_NOTE = ROOT / "examples" / "physical" / "light-blue" / "note.json"
BLUE_PAIR = ROOT / "examples" / "physical" / "blue-pair"
# Last acknowledged powered pose the team described as clear of the bars.
START = np.array([1300, 1148, 500])
PROBE_US = np.array([24, 16, 16])


def move_frames(start, end, duration, rebound=False):
    low, high = aim.MIN_PULSE_US, aim.MAX_PULSE_US
    frames = [(0, *map(int, start)), (duration, *map(int, end))]
    if not all(low <= p <= high for f in frames for p in f[1:]):
        raise ValueError("Requested pulse is outside the course controller's signal range.")
    if rebound:
        frames.append((duration, *map(int, start)))
    return frames


def measure_response(pose, observe, move):
    columns = []
    for axis, (joint, size) in enumerate(zip(("base", "shoulder", "elbow"), PROBE_US, strict=True)):
        print(f"Checking the camera before the {joint} nudge...", flush=True)
        before = observe()
        offset = pose.copy()
        offset[axis] += size
        print(f"Nudging the {joint} and returning to hover.", flush=True)
        move(move_frames(pose, offset, 450))
        try:
            after = observe()
        except ValueError:
            move(move_frames(offset, pose, 450))
            raise
        move(move_frames(offset, pose, 450))
        returned = observe()
        noise = np.linalg.norm(returned - before)
        response = after - (before + returned) / 2
        if np.linalg.norm(response) < max(4, 2.5*noise):
            raise ValueError(f"The {joint} nudge measured {np.linalg.norm(response):.1f} pixels with "
                             f"{noise:.1f} pixels of drift on return. Check whether that joint turned.")
        columns.append(response)
    matrix = np.column_stack(columns)
    correction(matrix, np.zeros(matrix.shape[0]))
    return matrix


def run(cap, view, move, run_dir):
    pose = START.copy()
    history = []

    def record(frames):
        move(frames)
        history.append(frames)
        save_json(run_dir / "commands.json", {"bar": "light blue", "completed_frames": history})

    def observe():
        samples = []
        for attempt in range(5):
            frame = fresh_frame(cap, discard=7 if attempt == 0 else 0)
            try:
                samples.append(view.observe(frame))
            except ValueError as exc:
                last_error = str(exc)
                failed_frame = frame
                continue
            if len(samples) == 3:
                return np.median(samples, axis=0)
        write_image(run_dir / "tracking-paused.jpg", failed_frame)
        raise ValueError(last_error)

    def status(message, **values):
        save_json(run_dir / "status.json", {"message": message, "pose_us": pose.tolist(), **values})
        print(message)

    record(move_frames(pose, pose, 200))
    status("Hover signal ready. Clear your hands, switch servo power ON, and check the mallet clears both rails.")
    matrix = None
    approaching = False
    while True:
        cmd = "STEP" if approaching else input(
            "GO calibrates and approaches light blue. CAL or STEP runs one stage. TAP strikes once. Q ends: "
        ).strip().upper()
        if cmd == "Q":
            return
        if cmd in ("GO", "CAL"):
            try:
                matrix = None
                matrix = measure_response(pose, observe, record)
            except ValueError as exc:
                status(f"Calibration paused. {exc} Holding at the hover. Q ends the test.")
                continue
            approaching = cmd == "GO"
            message = "Taking a camera-guided approach step." if approaching else "Type STEP for one approach step."
            status(f"Camera measured base, shoulder and elbow. {message}", response_pixels=matrix.tolist())
            continue
        if cmd not in ("STEP", "TAP") or matrix is None:
            print("Type CAL with the mallet raised and the test path clear.")
            continue
        try:
            error = view.goal - observe()
            factors = correction(matrix, error)
            peak = max(abs(factors))
            if cmd == "TAP" and peak > 1.5:
                print("Contact is still outside the locally measured stroke. Use STEP and check the gap.")
                continue
            if cmd == "STEP":
                # Approach partway and leave room for a down-and-back stroke.
                if peak <= 1.5:
                    approaching = False
                    status("Within one short stroke. Verify the head is just above light blue, then type TAP.",
                           correction_us=(factors * PROBE_US).tolist())
                    continue
                factors *= min(0.65, 1 / peak)
            target = pose + np.rint(PROBE_US * factors).astype(int)
            if np.array_equal(pose, target):
                approaching = False
                print("The image matches the contact reference. Start a tap from a raised hover.")
                continue
            frames = move_frames(pose, target, 145 if cmd == "TAP" else 550, rebound=cmd == "TAP")
        except ValueError as exc:
            approaching = False
            status(f"Camera approach paused. {exc}")
            continue
        record(frames)
        if cmd == "TAP":
            heard = input("Stroke returned to hover. What did you hear (ring, miss, dink, double)? ").strip()
            save_json(run_dir / "result.json", {"bar": "light blue", "observation": heard, "frames": frames})
            return
        pose = target
        try:
            remaining = np.linalg.norm(view.goal - observe())
        except ValueError as exc:
            status(f"Stopped at the new pose. {exc}")
            return
        if remaining >= np.linalg.norm(error):
            approaching = False
            status("The image did not get closer. Check the actual clearance before another calibration.")
            matrix = None
        else:
            status(f"Image error fell from {np.linalg.norm(error):.0f} to {remaining:.0f} pixels across the landmarks.")


def hover_masks(frame):
    small = cv.resize(frame, (320, 180), interpolation=cv.INTER_AREA)
    # This elbow view puts the playing area on the left and the tabletop on the right.
    hsv = cv.cvtColor(small[:, :195], cv.COLOR_BGR2HSV)
    # Compare each object separately so a large blue bar cannot hide a missing head.
    return [cv.inRange(hsv, lo, hi) > 0 for lo, hi in (
        ((13, 85, 55), (37, 255, 255)),  # yellow head
        ((72, 65, 35), (96, 255, 255)),  # light-blue bar
        ((97, 65, 35), (123, 255, 255)),  # dark-blue neighbor
    )]


def check_hover(cap, expected):
    for _ in range(3):
        frame = fresh_frame(cap, discard=0)
        for current, taught in zip(hover_masks(frame), expected, strict=True):
            union = np.count_nonzero(current | taught)
            if union < 150 or np.count_nonzero(current & taught) < 0.78 * union:
                raise ValueError("The live bars or mallet differ from the saved hover. Check the tabletop placement and supported arm pose.")


def replay(cap, expected, frames, move, run_dir):
    hover = frames[0][1:]
    check_hover(cap, expected)
    move(move_frames(hover, hover, 200))
    print("Hover signal ready. Clear hands, power the servos ON and watch the raised mallet settle over light blue.")
    if input("Type TAP for one stroke after it settles, or Enter to finish: ").strip().upper() != "TAP":
        return
    check_hover(cap, expected)
    move(frames)
    result = {"bar": "light blue", "controller_status": "completed", "frames": frames, "observation": None}
    save_json(run_dir / "result.json", result)
    heard = input("Returned to hover. What did you hear? Enter skips: ").strip()
    if heard:
        result["observation"] = heard
        save_json(run_dir / "result.json", result)


def run_blue_pair(cap, move, run_dir):
    take = read_json(BLUE_PAIR / "pair.json")
    start = tuple(take["frames"][0][1:])
    references = {
        "light blue": [load_image(BLUE_PAIR / name) for name in ("powered-light.jpg", "returned-light.jpg")],
        "dark blue": [load_image(BLUE_PAIR / "dark-hover.jpg")],
    }
    alignment = load_image(SAVED_NOTE.with_name("hover.jpg"))

    def observe():
        return fresh_frame(cap, discard=0)

    def verify(color):
        for _ in range(3):
            frame = observe()
            if not any(matches_hover(frame, ref, color) for ref in references[color]):
                write_image(run_dir / "alignment-paused.jpg", frame)
                raise ValueError(f"The mallet or {color} playing face differs from the saved hover. Holding here.")

    def reposition(before, after):
        move(move_frames(before, after, 500))
        sleep(.35)

    move(move_frames(start, start, 200))
    print("Hover signal ready. Clear hands, switch servo power ON and let the arm settle.")
    if input("With clearance above both rails, type PLAY for light blue and dark blue: ").strip().upper() != "PLAY":
        return
    verify("light blue")
    dark = guide_dark_blue(start, alignment, observe, reposition)
    verify("dark blue")
    reposition(dark, start)
    verify("light blue")

    # Use the base heading measured in this run, retaining the bench-tested pulse timings.
    taught_dark_base = take["frames"][-1][1]
    frames = [(dt, dark[0] if base == taught_dark_base else base, shoulder, elbow)
              for dt, base, shoulder, elbow in take["frames"]]
    move(frames)
    result = {**take, "frames": frames, "observation": None}
    save_json(run_dir / "pair.json", result)
    sleep(.35)
    verify("dark blue")
    reposition(dark, start)
    heard = input("Returned to light blue. What did you hear? Enter skips: ").strip()
    if heard:
        result["observation"] = heard
        save_json(run_dir / "pair.json", result)


def main():
    mode = input("FLIPPED-SCALE = all eight flipped, ORANGE-YELLOW = flipped pair, ORANGE = one flipped orange tap, ORIENT = read the stationary camera, SURVEY = raised orientation scan, DARK = tap dark blue with the bracket secured, SCALE = up and back, SONG = Hot Cross Buns, TRIO = three notes, PAIR = blue pair, REPLAY = light blue, Enter = calibration: ").strip().upper()
    if mode in ("ORANGE", "ORANGE-YELLOW", "FLIPPED-SCALE"):
        from .flipped_orange import main as replay_orange
        replay_orange(with_yellow=(mode == "ORANGE-YELLOW"), full_scale=(mode == "FLIPPED-SCALE"))
        return
    if mode in ("ORIENT", "SURVEY"):
        from . import orientation
        if mode == "ORIENT":
            orientation.main()
        else:
            orientation.survey()
        return
    if mode in ("DARK", "SCALE", "SONG", "TRIO"):
        from .keyboard_demo import main as keyboard_demo
        keyboard_demo(mode)
        return
    if mode in ("REPLAY", "PAIR"):
        note = read_json(SAVED_NOTE)
        image_path = BLUE_PAIR / "powered-light.jpg" if mode == "PAIR" else SAVED_NOTE.parent / note["reference_image"]
        reference = load_image(image_path)
        expected = hover_masks(reference)
        cap = LiveView(reference)
        try:
            print("Leave the instrument in its saved spot. With USB connected and external servo power OFF,")
            print("support the arm near the raised light-blue pose. Compare the live view on the left to the saved view on the right.")
            if input("When aligned with servo power OFF, press Enter to prepare, or Q to end: ").strip():
                return
            if mode == "REPLAY":
                check_hover(cap, expected)
            with open_port("COM3") as io:
                identify(io)
                run_dir = ROOT / "runs" / "camera-note" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                def move(frames):
                    if not cap.running:
                        raise ValueError("The live camera is closed.")
                    play_frames(io, aim.CONFIG, frames)
                if mode == "PAIR":
                    run_blue_pair(cap, move, run_dir)
                else:
                    replay(cap, expected, note["frames"], move, run_dir)
        finally:
            cap.release()
        return
    if mode:
        return
    view = ContactView(load_image(REFERENCE))
    cap = open_webcam()
    try:
        print("Light-blue camera test. Keep external servo power OFF and USB connected.")
        print("Support the arm near its previous powered hover, about 1¼ inches above the bars. Clear the sweep.")
        if input("With servo power OFF, press Enter to prepare the hover signal, or Q to quit: ").strip():
            return
        with open_port("COM3") as io:
            identify(io)
            run_dir = ROOT / "runs" / "camera-note" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            run(cap, view, lambda frames: play_frames(io, aim.CONFIG, frames), run_dir)
    finally:
        cap.release()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, cv.error, KeyboardInterrupt, EOFError) as exc:
        print(f"Camera note stopped. {exc}")
    finally:
        print("Support the arm and switch OFF external servo power.")
