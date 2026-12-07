"""Command-line entry points. Run python -m xylo --help from the project folder."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .audio import ring_report, timing_report
from .motion import Planner, read_score, write_plan
from .rig import Rig, read_json, save_json
from .simulation import ROOT, run_demo
from .transport import perform
from .viewer import write_viewer
from .vision import (
    calibrate,
    color_mask,
    load_image,
    printable_markers,
    scan,
    write_image,
)


def display(value):
    print(json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False))


def write_scan(out, rig, frame, calibration):
    invalid = {"valid": False, "rig_id": rig.name, "error": "Scan incomplete"}
    save_json(out / "scan.json", invalid)
    write_image(out / "camera.png", frame)
    write_image(out / "mask.png", color_mask(rig, frame))
    try:
        mapped, overlay = scan(rig, frame, calibration)
    except ValueError as err:
        save_json(out / "scan.json", {**invalid, "error": str(err)})
        write_image(out / "detected-bars.png", frame)
        raise
    write_image(out / "detected-bars.png", overlay)
    save_json(out / "scan.json", mapped)
    return mapped


def build_for(rig, mapped, score, args):
    if mapped.get("valid") is False:
        raise ValueError(f"Invalid scan: {mapped.get('error', 'scan again')}")
    if mapped["rig_id"] != rig.name:
        raise ValueError("Saved scan belongs to another rig")
    targets = mapped["targets_mm"]
    plan = Planner(rig).build(targets, score, args.bpm, args.hover_only, args.fit_tempo)
    write_plan(args.out, plan)
    write_viewer(args.out / "preview.html", rig, targets, plan, synthetic=rig.name == "example")
    display(
        {
            "output": str(args.out.resolve()),
            "requested_bpm": plan["requested_bpm"],
            "bpm": plan["bpm"],
            "notes": len(plan["cues"]),
            "frames": len(plan["frames"]),
            "duration_ms": plan["duration_ms"],
            "limiting_pair": plan["limiting_pair"],
            "park_joint_degrees": rig.angles(rig.park).round(2).tolist(),
            "park_pulses_us": plan["frames"][0][1:],
        }
    )
    return plan


def get_score(song, rig):
    if song in ("repeat", "adjacent", "leap"):
        second = {"repeat": 0, "adjacent": 1, "leap": -1}[song]
        pair = (rig.notes[0], rig.notes[second])
        return [(pair[i % 2], 1.0) for i in range(10)]
    if song in ("buns", "buns-eighths"):
        if len(rig.notes) < 3:
            raise ValueError("The built-in melody needs three bars")
        filename = "hot-cross-buns-quarters.csv" if song == "buns" else "hot-cross-buns.csv"
        transpose = dict(zip(("C5", "D5", "E5"), rig.notes[:3], strict=True))
        return [(transpose.get(n, n), b) for n, b in read_score(ROOT / "songs" / filename, rig)]
    return read_score(song, rig)


def parser():
    root = argparse.ArgumentParser(description="Camera-guided three-axis xylophone player")
    sub = root.add_subparsers(dest="cmd", required=True)

    def command(name, desc):
        return sub.add_parser(name, help=desc, description=desc)

    def rig_arg(p):
        p.add_argument("--rig", type=Path, required=True, help="Measured rig JSON or config/example.json")

    def camera_args(p, live_only=False):
        group = p.add_mutually_exclusive_group()
        group.add_argument("--camera", type=int, default=0, help="OpenCV camera index (default 0)")
        if not live_only:
            group.add_argument("--image", type=Path, help="Recorded frame instead of a live snapshot")

    def play_args(p, default=60):
        p.add_argument("--bpm", type=float, default=default)
        p.add_argument("--hover-only", action="store_true", help="Rehearse above the bars")
        p.add_argument("--fit-tempo", action="store_true", help="Slow the entire score if needed")
        p.add_argument(
            "--out", type=Path, required=True, help="Directory for trajectory, onset table and preview"
        )

    p = command("demo", "Exercise camera, kinematics and timing on three synthetic placements")
    p.add_argument("--out", type=Path, default=Path("runs/demo"))
    p.add_argument("--bpm", type=float, default=90)
    p = command("init", "Create an editable bench configuration and printable markers")
    p.add_argument("--out", type=Path, default=Path("bench"))
    p = command("markers", "Write a printable sheet of camera markers")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--low-id", type=int, default=23, choices=range(5, 50), metavar="5..49")
    command("ports", "List detected serial ports without opening them")
    p = command("calibrate", "Fit four reference marks and verify the independent fifth mark")
    rig_arg(p)
    camera_args(p)
    p.add_argument("--out", type=Path, required=True, help="Calibration JSON file")
    p = command("scan", "Read all bars and export an annotated image")
    rig_arg(p)
    camera_args(p)
    p.add_argument("--calibration", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = command("plan", "Build a dry-run trajectory from a saved scan")
    rig_arg(p)
    play_args(p)
    p.add_argument("--scan", type=Path, required=True)
    p.add_argument(
        "--song",
        default="buns",
        help="buns, buns-eighths, scale, repeat, adjacent, leap or a note,beats CSV",
    )
    p = command("play", "Rescan the live instrument, preflight a score and run it on a Mega")
    rig_arg(p)
    camera_args(p, live_only=True)
    play_args(p)
    p.add_argument("--song", default="buns")
    p.add_argument("--calibration", type=Path, required=True)
    p.add_argument("--port", required=True)
    p = command("tap", "Rehearse or strike one physically measured bar without using the camera")
    rig_arg(p)
    play_args(p, default=45)
    p.add_argument("--note", required=True)
    p.add_argument("--xy", type=float, nargs=2, required=True, metavar=("X_MM", "Y_MM"))
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--port", help="Attach only when the arm is physically parked; omitted means dry run")
    p = command("timing", "Compare a played WAV with the planned pitches and audible onsets")
    rig_arg(p)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--wav", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = command("ring", "Compare isolated hand and robot taps on the same bar")
    p.add_argument("--hand", type=Path, required=True)
    p.add_argument("--robot", type=Path, required=True)
    p.add_argument("--hz", type=float, help="Measure decay around a known bar fundamental")
    p.add_argument("--out", type=Path, required=True)
    return root


def main(argv=None):
    a = parser().parse_args(argv)
    if a.cmd in ("plan", "tap", "play"):
        port = getattr(a, "port", None)
        receipt = {
            "command": a.cmd,
            "port": port,
            "hover_only": a.hover_only,
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "status": "incomplete",
        }
        # Clear any prior completion before reading the rig or touching the controller.
        save_json(a.out / "execution.json", receipt)
    if a.cmd == "ports":
        from serial.tools.list_ports import comports

        display([{"port": p.device, "description": p.description} for p in comports()])
        return
    if a.cmd == "init":
        dest = a.out / "rig.json"
        if dest.exists():
            raise ValueError(f"{dest} already exists")
        cfg = read_json(ROOT / "config/example.json")
        cfg["rig_id"] = "bench"
        cfg["hardware_calibrated"] = False
        save_json(dest, cfg)
        printable_markers(a.out / "markers.html", cfg["camera"]["low_marker_id"])
        print(f"Measure the example values in {dest} before enabling hardware.")
        return
    if a.cmd == "markers":
        printable_markers(a.out, a.low_id)
        return
    if a.cmd == "demo":
        display(run_demo(a.out, a.bpm))
        return
    if a.cmd == "ring":
        report = ring_report(a.hand, a.robot, a.hz)
        save_json(a.out, report)
        display({k: v for k, v in report.items() if not k.endswith("_taps")})
        return
    rig = Rig(read_json(a.rig))
    if a.cmd == "timing":
        report = timing_report(rig, read_json(a.plan), a.wav)
        save_json(a.out, report)
        display({k: v for k, v in report.items() if k != "details"})
        return
    if a.cmd in ("calibrate", "scan", "play"):
        if a.cmd == "play":
            rig.require_hardware()
        frame = load_image(getattr(a, "image", None), a.camera)
        if a.cmd == "calibrate":
            calibration = calibrate(rig, frame)
            save_json(a.out, calibration)
            print(f"Independent error {calibration['check_error_mm']:.3f} mm; wrote {a.out}")
            return
        mapped = write_scan(a.out, rig, frame, read_json(a.calibration))
        if a.cmd == "scan":
            display(mapped)
            return
    elif a.cmd == "plan":
        mapped = read_json(a.scan)
    elif a.cmd == "tap":
        if a.port:
            rig.require_hardware()
        if not 1 <= a.count <= 100 or a.note not in rig.bars:
            raise ValueError("Choose a configured note and 1 to 100 taps")
        mapped = {"rig_id": rig.name, "targets_mm": {a.note: [*a.xy, rig.bars[a.note]["z_mm"]]}}
    score = [(a.note, 1)] * a.count if a.cmd == "tap" else get_score(a.song, rig)
    plan = build_for(rig, mapped, score, a)
    receipt.update(
        rig_id=rig.name,
        trajectory_sha256=hashlib.sha256((a.out / "trajectory.json").read_bytes()).hexdigest(),
    )
    if port:
        perform(port, rig, plan)
        receipt["status"] = "controller_completed"
        print("Controller completed the trajectory and returned to park.")
    else:
        receipt["status"] = "planned"
    receipt["finished_utc"] = datetime.now(timezone.utc).isoformat()
    save_json(a.out / "execution.json", receipt)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, OSError, RuntimeError, ZeroDivisionError) as exc:
        print(f"Xylophone: {exc}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        print("Interrupted. Check the arm position before restarting.", file=sys.stderr)
        sys.exit(130)
