"""Operator-run lateral aiming check using the measured bar spacing."""

import sys
from datetime import datetime, timezone
from pathlib import Path

from .base_reference import open_port, play_frames
from .lift_check import SHOULDER_UP
from .rig import save_json
from .transport import identify


# One gap subtends atan2(8.5 / 7, 10) = 6.92 degrees at yellow.
# At the bench base calibration of 12.083 us/degree this rounds to 84 us.
base, shoulder, elbow = SHOULDER_UP
ESTIMATED_GAP_US = 84
TRIM_US = 8
# Explore one neighbor at a time. The operator observes each small trim.
MAX_GAP_US = 2 * ESTIMATED_GAP_US
RUNS_DIR = Path(__file__).resolve().parents[1] / "runs" / "bar-hover"
CONFIG = (
    f"CFG 64 25000 0 {base} {base + MAX_GAP_US} "
    f"1 {shoulder} {shoulder + 1} 2 {elbow} {elbow + 1}"
)


def move_base(io, start, end):
    play_frames(io, CONFIG, [(0, start, shoulder, elbow), (650, end, shoulder, elbow)])


def check_neighbor(io, start_color, end_color):
    pulse = base + ESTIMATED_GAP_US
    move_base(io, base, pulse)
    print(f"Look straight down. Aim for the middle of {end_color} across its width.")
    print("Type + to go a little farther, or - to go back a little. Press Enter after each command.")
    print("SAVE records a centered hover and returns to the start. Enter alone returns without saving.")
    while True:
        action = input("Enter +, -, SAVE, Enter to return, or Q to stop here: ").strip().upper()
        if action == "Q":
            return
        if action in ("", "SAVE"):
            if action == "SAVE":
                now = datetime.now(timezone.utc)
                path = RUNS_DIR / now.strftime("%Y%m%dT%H%M%S%fZ") / "result.json"
                save_json(path, {
                    "observation": "Operator aligned the raised mallet across the width of each bar.",
                    "start_bar": start_color, "neighbor_bar": end_color,
                    "start_base_us": base, "neighbor_base_us": pulse,
                    "local_gap_us": pulse - base, "shoulder_us": shoulder, "elbow_us": elbow,
                })
                print(f"Saved {start_color} to {end_color}, {pulse - base} us. Record: {path}")
            move_base(io, pulse, base)
            print(f"Return complete. Check whether the head is centered over {start_color} again.")
            return
        if action not in ("+", "-"):
            print("Use one of the displayed commands.")
            continue
        target = pulse + (TRIM_US if action == "+" else -TRIM_US)
        if not base < target <= base + MAX_GAP_US:
            print("End of this one-bar adjustment range. Press Enter to return if alignment is still off.")
            continue
        move_base(io, pulse, target)
        pulse = target


def main():
    print("Calibrate one sideways hover on the xylophone")
    print("Close Arduino IDE and other robot-test windows. Leave the Mega connected by USB.")
    print("Switch OFF external servo power. Keep the FIRST-TAP wiring and fixed wrist.")
    print("Move the instrument clear and support the arm near its previous raised position.")
    if input("With power off, press Enter to prepare the raised pose, or Q to quit: ").strip():
        return
    with open_port("COM3") as io:
        identify(io)
        play_frames(io, CONFIG, [(0, *SHOULDER_UP), (200, *SHOULDER_UP)])
        print("Signal ready. Clear the arm's path, then switch ON servo power. The arm may move immediately.")
        print("Once steady, slide the instrument in by its frame, with room below the mallet and bracket.")
        print("Set the row crosswise to the arm. Look straight down and slide the frame until dark blue")
        print("is centered under the head, midway between the white rails. Leave the instrument in place.")
        print("For the earlier yellow setup, center yellow instead. Clear hands and tools from the sweep.")
        start = input("Type BLUE when centered over dark blue, or HOVER for yellow. Enter ends the test: ").strip().upper()
        if start == "BLUE":
            check_neighbor(io, "dark blue", "light blue")
        elif start == "HOVER":
            check_neighbor(io, "yellow", "orange")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("Test interrupted.")
        sys.exit(1)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Test stopped. {exc}")
        sys.exit(1)
    finally:
        print("Slide the instrument clear if the arm is steady. Support the arm and switch OFF external servo power.")
