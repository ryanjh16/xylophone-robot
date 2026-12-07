"""Operator-started pitch checks in free air on the three course-arm channels."""

import sys

from .base_reference import HOME_US, open_port, play_frames
from .transport import identify


# Base is the observed base reference. Pitch channels start at the paired
# P3_ALTERNATE values in Demo 3's recorded_reference_poses.csv.
REST = (HOME_US, 1257, 876)
SHOULDER_UP = (HOME_US, 1287, 876)
ELBOW_UP = (HOME_US, 1257, 901)
CONFIG = "CFG 64 25000 0 1300 1301 1 1257 1287 2 876 901"


def excursion(target):
    return [(0, *REST), (425, *target), (350, *target), (425, *REST)]


def main():
    print("First lift in open air")
    print("Close Arduino IDE and the earlier base-test window. Leave the Mega on USB.")
    print("External servo power OFF. Connect base to 0, shoulder to 1 and elbow to 2.")
    print("Keep the other servo leads disconnected and the unused wrist fixed in playing position.")
    print("Move the xylophone and loose wires clear. Support the arm against a fall; allow it to lift.")
    print("The starting command uses the Demo 3 pitch pair, with elbow up and base at its new mark.")
    print("Expect roughly 10 inches forward and 6 inches above the table at the mallet.")
    print("With power off, support it near that position without forcing a joint.")
    input("Press Enter with the external servo supply still OFF to prepare the signals. ")
    with open_port("COM3") as io:
        identify(io)
        play_frames(io, CONFIG, [(0, *REST), (200, *REST)])
        print("Signals ready. Clear your hands, keep the switch accessible, then turn ON servo power.")
        print("The arm can move immediately to the starting pose. If it drops, binds or buzzes continuously, switch OFF.")
        if input("Once steady and clear, press Enter for the SHOULDER lift, or Q to end: ").strip():
            return
        play_frames(io, CONFIG, excursion(SHOULDER_UP))
        print("The shoulder should have raised the mallet about half an inch, then returned it.")
        if input("If it rose and returned cleanly, press Enter for the ELBOW lift. Otherwise type Q to end: ").strip():
            return
        play_frames(io, CONFIG, excursion(ELBOW_UP))
        print("The elbow should have raised the mallet about a quarter inch and returned it.")
        print("Report what the mallet actually did on each lift.")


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
