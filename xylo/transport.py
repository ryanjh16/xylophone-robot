"""Versioned, acknowledged USB serial transport for the Mega sketch."""

import time

import serial

from .motion import MAX_FRAMES


def send(io, line):
    io.write((line + "\n").encode("ascii"))


def receive(io):
    return io.readline().decode("ascii", errors="replace").strip()


def exchange(io, cmd, expected="OK"):
    send(io, cmd)
    deadline = time.monotonic() + 1.0
    result = receive(io)
    # A final PING can cross DONE and leave PONG ahead of the next acknowledgement.
    while result == "PONG" and result != expected and time.monotonic() < deadline:
        result = receive(io)
    if result != expected:
        raise RuntimeError(f"{cmd.split()[0]} expected {expected}, received {result or 'timeout'}")


def identify(io):
    # Opening USB serial resets the Mega. Allow its bootloader to exit before writing.
    time.sleep(3)
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        send(io, "HELLO")
        if receive(io) == "XYLO 1 640":
            return
        time.sleep(0.15)
    raise RuntimeError("No XYLO 1 reply. Check the selected port and the uploaded sketch.")


def transfer(io, rig, plan):
    rig.require_hardware()
    if plan["rig_id"] != rig.name or not 2 <= len(plan["frames"]) <= MAX_FRAMES:
        raise ValueError("Trajectory and controller configuration are incompatible")
    board = rig.data.get("pca9685", {})
    fields = [str(board.get("address", 64)), str(board.get("oscillator_khz", 25000))]
    for servo in rig.servos:
        fields.extend(str(int(v)) for v in (servo.channel, *servo.limits_us))
    start_frames(io, "CFG " + " ".join(fields), plan["frames"])


def start_frames(io, config, frames):
    if not 2 <= len(frames) <= MAX_FRAMES:
        raise ValueError("Trajectory does not fit in the Mega buffer")
    exchange(io, config)
    exchange(io, f"LOAD {len(frames)}")
    for frame in frames:
        exchange(io, "P " + " ".join(map(str, frame)))
    exchange(io, "RUN", "RUNNING")


def wait_done(io, duration_ms, active=lambda: True):
    end = time.monotonic() + duration_ms / 1000 + 3
    last_ping = last_reply = time.monotonic()
    while time.monotonic() < end:
        if not active():
            raise RuntimeError("Playback interrupted")
        if time.monotonic() - last_ping >= 0.25:
            send(io, "PING")
            last_ping = time.monotonic()
        result = receive(io)
        if result == "DONE":
            return
        if result == "PONG":
            last_reply = time.monotonic()
        elif result:
            raise RuntimeError(f"Board stopped: {result}")
        if time.monotonic() - last_reply > 2:
            raise RuntimeError("Lost the controller heartbeat")
    raise RuntimeError("Controller did not report DONE")


def perform(port, rig, plan):
    rig.require_hardware()
    with serial.Serial(port, 115200, timeout=0.35, write_timeout=1) as io:
        identify(io)
        try:
            transfer(io, rig, plan)
            wait_done(io, plan["duration_ms"])
        except BaseException:
            try:
                send(io, "STOP")
            except (OSError, serial.SerialException):
                pass
            raise
