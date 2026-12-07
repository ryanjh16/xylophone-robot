"""Teach and tap one stationary tabletop bar from the observed dark-blue hover."""

import sys
from datetime import datetime, timezone
from pathlib import Path

from . import aim
from .base_reference import open_port, play_frames
from .lift_check import CONFIG as LIFT_CONFIG, ELBOW_UP, REST, SHOULDER_UP
from .motion import Planner
from .rig import Rig, read_json, save_json
from .transport import identify


ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs" / "first-tap"
CONFIG = aim.CONFIG
LOWER_STEP_MM = 15
LIFT_MM = 12
JOG_MS = 450
STROKE_MS = 150


def vertical_frames(planner, xy, start_z, *legs):
    """Each leg ends at a new underside height with the same XY target."""
    rig = planner.rig
    start = (*xy, start_z)
    frames = [(0, *rig.pulses(rig.angles(start)))]
    for end_z, duration in legs:
        end = (*xy, end_z)
        section = planner.section(start, end, duration)
        frames.extend((dt, *pulses) for dt, pulses in section.samples)
        start = end
    return frames


def check_joints(move):
    """Hold each previously tested pulse pair for a side view under load."""
    print("Height check. Keep the instrument on its feet. Keep the whole sweep clear.")
    print("View the arm side-on, at pivot height, with A, B, the mallet head and the bar top visible.")
    print("A short video from this point can show which joint responds to each command.")
    if input("Once the high hover is steady, Enter lowers shoulder A one small step. Q ends: ").strip():
        return
    move([(0, *SHOULDER_UP), (450, *REST)], "shoulder A lowered alone; side-photo pose", LIFT_CONFIG)
    print("PHOTO POSE. The arm is holding. Take a side photo here while it is steady.")
    print("If the arm strained or A did not respond, end here and report what moved.")
    if input("Enter lifts elbow B one small step with A fixed. Q ends: ").strip():
        return
    move([(0, *REST), (450, *ELBOW_UP)], "elbow B lifted alone", LIFT_CONFIG)
    print("Observe whether the forearm rotated at B relative to the upper arm.")
    if input("With the path clear, Enter returns both joints one at a time. Q ends: ").strip():
        return
    move([(0, *ELBOW_UP), (450, *REST), (450, *SHOULDER_UP)], "returned to high hover", LIFT_CONFIG)


def tap_once(move, stroke, details, config):
    print("Check that the head is raised over dark blue and the shaft clears both rails.")
    if input("Type TAP for one down-and-up stroke, or press Enter to finish: ").strip().upper() != "TAP":
        return False
    move(stroke, "tap returned to hover", config)
    now = datetime.now(timezone.utc)
    path = RUNS / now.strftime("%Y%m%dT%H%M%S%fZ") / "result.json"
    result = {
        "controller_status": "completed",
        "finished_utc": now.isoformat(),
        "bar": "dark blue",
        "channel_order": ["base", "shoulder", "elbow"],
        **details,
        "frames_ms_us": stroke,
        "observation": None,
    }
    save_json(path, result)
    print(f"Stroke complete. Saved controller result to {path}")
    heard = input("What did you hear (ring, miss, dink, double)? Enter skips: ").strip()
    if heard:
        result["observation"] = heard
        save_json(path, result)
    return True


def teach_height(move, planner, xy, current_z, high_z):
    plane = planner.rig.camera["plane_z_mm"]
    print("Sight along the bar from the side. Keep hands out of the arm's path.")
    print("DOWN commands up to 10 mm. FINE commands 1 mm.")
    print("With MORE than 1 inch of visible clearance, LOWER commands one slow 15 mm step, including past the old limit.")
    print("At 1 inch or less use FINE. Stop if the head leaves the bar, a bracket nears the frame, or a joint binds.")
    print("If the head starts drifting past the row, type AIM while the head is still high and clear.")
    print("DOWN switches to fine steps near the nominal bar height. UP lifts 2 mm. Q stops here.")
    while True:
        command = input("LOWER / DOWN / FINE / UP / AIM / READY / Q: ").strip().upper()
        if command == "Q":
            return None
        if command == "AIM":
            pose = planner.rig.pulses(planner.rig.angles((*xy, current_z)))
            taught = aim.teach_bar(move, pose)
            if taught is not None:
                stroke, details = taught
                tap_once(move, stroke, details, aim.CONFIG)
            return None
        if command == "READY":
            if current_z + LIFT_MM > high_z + 1e-6:
                print("Still near the starting hover. Sight the actual gap before setting the stroke.")
                continue
            return current_z
        if command == "LOWER":
            target = current_z - LOWER_STEP_MM
        elif command == "DOWN" and current_z > plane + LIFT_MM + 1e-6:
            target = max(current_z - 10, plane + LIFT_MM)
        elif command in ("DOWN", "FINE"):
            target = current_z - 1
        elif command == "UP":
            target = current_z + 2
        else:
            print("Enter one of the displayed commands. Each move stops and waits.")
            continue
        duration = 800 if command == "LOWER" else JOG_MS
        try:
            frames = vertical_frames(planner, xy, current_z, (target, duration))
        except ValueError as exc:
            print(f"Holding here. {exc}. Use FINE for a shorter move or AIM for direct joint control.")
            continue
        move(frames, command)
        print(f"Step {target - current_z:+.1f} mm. Total commanded drop {high_z - target:.1f} mm.")
        print("Check the visible gap and arm clearance before the next step.")
        current_z = target


def main():
    data = read_json(ROOT / "bench" / "rig.json")
    for servo in data["servos"]:
        servo["limits_us"] = [aim.MIN_PULSE_US, aim.MAX_PULSE_US]
        servo["limits_deg"] = sorted(servo["reference_deg"] + (us - servo["reference_us"]) / servo["us_per_deg"]
                                    for us in servo["limits_us"])
    rig = Rig(data)
    planner = Planner(rig)
    angles = [
        servo.reference_deg + (pulse - servo.reference_us) / servo.us_per_deg
        for pulse, servo in zip(SHOULDER_UP, rig.servos, strict=True)
    ]
    x, y, high_z = rig.forward(angles)
    xy = (x, y)
    if rig.pulses(rig.angles((x, y, high_z))) != SHOULDER_UP:
        raise ValueError("The bench geometry no longer reproduces the saved dark-blue hover.")

    print("Tabletop tap on dark blue. Leave the xylophone on its own feet in the saved blue-bar position.")
    print("Close Arduino IDE and the hover window. Keep the Mega on USB and external servo power OFF.")
    print("Start near the previous raised hover with the arm supported and the power-on path clear.")
    mode = input("With servo power OFF, press Enter for the tap test, CHECK for the joint height check, or Q to quit: ").strip().upper()
    if mode not in ("", "CHECK"):
        return
    with open_port("COM3") as io:
        identify(io)
        run_dir = RUNS / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        history = []

        def move(frames, stage, config=CONFIG):
            play_frames(io, config, frames)
            pulses = frames[-1][1:]
            angles = [s.reference_deg + (p - s.reference_us) / s.us_per_deg
                      for s, p in zip(rig.servos, pulses, strict=True)]
            history.append({
                "stage": stage,
                "completed_utc": datetime.now(timezone.utc).isoformat(),
                "command_us": dict(zip(("base", "shoulder", "elbow"), pulses, strict=True)),
                "modeled_tip_xyz_mm": rig.forward(angles).round(2).tolist(),
            })
            save_json(run_dir / "approach.json", {"completed_commands": history})

        move([(0, *SHOULDER_UP), (200, *SHOULDER_UP)], "high hover signal prepared")
        print("Signal ready. Clear your hands and turn ON servo power. Wait for the arm to settle.")
        if mode == "CHECK":
            check_joints(move)
            return
        print("Look down to check the head is over dark blue, between the white rails. Q quits if it is off.")
        current_z = high_z
        while True:
            print("Stop descending at a visible 2-3 mm gap. Type READY there to lift for one tap.")
            brake_z = teach_height(move, planner, xy, current_z, high_z)
            if brake_z is None:
                return
            hover_z = brake_z + LIFT_MM
            stroke = vertical_frames(planner, xy, hover_z, (brake_z, STROKE_MS), (hover_z, STROKE_MS))
            move(vertical_frames(planner, xy, brake_z, (hover_z, JOG_MS)), "raised for tap")
            details = {
                "nominal_bar_top_mm": rig.camera["plane_z_mm"],
                "commanded_brake_z_mm": round(brake_z, 2),
                "commanded_hover_z_mm": round(hover_z, 2),
            }
            if not tap_once(move, stroke, details, CONFIG):
                return
            if input("Type TUNE to adjust again from this hover, or press Enter to finish: ").strip().upper() != "TUNE":
                return
            current_z = hover_z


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
        print("Support the arm against a fall and switch OFF external servo power.")
