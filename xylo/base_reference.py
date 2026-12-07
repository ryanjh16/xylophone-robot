"""Bench-only base reference using the existing XYLO 1 firmware. Run locally."""

import sys
import time

import serial

from .transport import exchange, identify, receive, send


# The previous Xbox controller used 1300 us for base HOME on channel 0.
# Three outputs are required by the sketch. Outputs 14 and 15 must be empty.
HOME_US = 1300
STEP_US = 36
CONFIG = "CFG 64 25000 0 1300 1336 14 1300 1301 15 1300 1301"
REFERENCE = ((0, HOME_US), (200, HOME_US))
# Total duration stays below the sketch's 1500 ms heartbeat timeout.
OUT_AND_BACK = ((0, HOME_US), (420, HOME_US + STEP_US), (260, HOME_US + STEP_US), (420, HOME_US))


def open_port(port):
    while True:
        try:
            return serial.Serial(port, 115200, timeout=0.25, write_timeout=1)
        except serial.SerialException as exc:
            if "access is denied" not in str(exc).lower() and "permissionerror(13" not in str(exc).lower():
                raise
            print(f"Windows denied access to {port}. Keep external servo power OFF.")
            print("Close Arduino IDE (including Serial Monitor and Serial Plotter) and any other robot-test window.")
            if input("Press Enter to retry the port, or type Q to quit: ").strip().upper() == "Q":
                raise SystemExit(1)


def play_base(io, frames):
    play_frames(io, CONFIG, [(dt, base, HOME_US, HOME_US) for dt, base in frames])


def play_frames(io, config, frames):
    # The commissioning sequences finish within one firmware heartbeat interval.
    if sum(frame[0] for frame in frames) >= 1500:
        raise ValueError("Commissioning sequence exceeds the heartbeat interval.")
    exchange(io, config)
    exchange(io, f"LOAD {len(frames)}")
    for dt, base, shoulder, elbow in frames:
        exchange(io, f"P {dt} {base} {shoulder} {elbow}")
    try:
        exchange(io, "RUN", "RUNNING")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            reply = receive(io)
            if reply == "DONE":
                return
            if reply:
                raise RuntimeError(f"Mega reported {reply}")
        raise RuntimeError("No completion from the Mega.")
    except BaseException:
        try:
            send(io, "STOP")
        except OSError:
            pass
        raise


def main(port="COM3"):
    print("First base movement")
    print("Switch OFF the external servo supply. Keep the Mega connected by USB.")
    print("Support the arm so it cannot drop and the base can turn freely.")
    print("Label and unplug the other servo leads at the driver. Leave only BASE on channel 0.")
    print("Clear the full turning arc of hands, cables and the xylophone. Keep the power switch close.")
    input("With that setup and servo power still OFF, press Enter to prepare the signal. ")
    with open_port(port) as io:
        print(f"Opened {port}. Waiting for the Mega to restart...")
        identify(io)
        play_base(io, REFERENCE)
        print("\nThe reference signal is ready. Switch ON external servo power with hands clear.")
        print("The base can turn immediately toward its old HOME angle. That first turn can exceed 3 degrees.")
        print("If it binds, buzzes continuously or keeps pushing, switch OFF servo power and quit.")
        input("Once the base has settled, press Enter for the small out-and-back movement. ")
        play_base(io, OUT_AND_BACK)
        print("\nThe Mega finished the sequence. If you saw it move and return, mark that heading on the table.")
        print("This heading can serve as the new straight-ahead direction at 1300 us.")
        print("Switch OFF external servo power before reconnecting any leads.")


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "COM3")
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Switch OFF the external servo supply.")
        sys.exit(1)
    except (OSError, RuntimeError) as exc:
        print(f"Test stopped. Switch OFF the external servo supply. {exc}")
        sys.exit(1)
