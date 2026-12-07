"""Operator-guided alignment of the mounted mallet over a stationary bar."""

# The uploaded sketch accepts these pulse widths. They describe the signal
# format, not the mechanical endpoints of the mounted joints.
MIN_PULSE_US, MAX_PULSE_US = 400, 3000
CONFIG = "CFG 64 25000 " + " ".join(
    f"{channel} {MIN_PULSE_US} {MAX_PULSE_US}" for channel in range(3)
)
JOGS = {
    "BLUE": (0, 8), "PURPLE": (0, -8),
    "LIFT": (1, 20), "LOWER": (1, -20),
    "OPEN": (2, 16), "FOLD": (2, -16),
}


def timed_path(poses, duration):
    """Visit each taught pose once and distribute exactly duration milliseconds."""
    n = len(poses) - 1
    times = [round(i * duration / n) for i in range(n + 1)]
    return [(0, *poses[0])] + [(times[i] - times[i-1], *poses[i]) for i in range(1, n + 1)]


def teach_bar(move, start_pose):
    pose = tuple(start_pose)
    trail = [pose]
    marked = False
    fine = False
    print("AIM holds here. Keep the xylophone in place and look down over dark blue.")
    print("While well above both rails, try FOLD once to bend elbow B. Watch whether the head comes toward the base.")
    print("OPEN reverses elbow direction. LIFT / LOWER move shoulder A. BLUE / PURPLE trim the base along the row.")
    print("Each command nudges once. FINE selects smaller nudges. UNDO reverses the last step.")
    print("Watch the joint before nudging again. Cut servo power if it stalls or keeps buzzing.")
    print("When centered about 10-15 mm above dark blue, type HOVER to teach that position.")
    while True:
        cmd = input("AIM command (Q ends): ").strip().upper()
        if cmd == "Q":
            return None
        if cmd == "FINE":
            fine = True
            print("Fine steps selected.")
            continue
        if cmd == "HOVER":
            marked = fine = True
            trail = [pose]
            print("Hover marked. Use small LOWER or FOLD steps while centered. UNDO reverses one.")
            print("At a visible 2-3 mm gap type READY to lift along those same steps. AIM clears the mark for realignment.")
            continue
        if cmd == "AIM":
            marked = False
            trail = [pose]
            print("Alignment unlocked. Raise clear of the rails before changing reach or base angle.")
            continue
        if cmd == "READY":
            if not marked or len(trail) < 2:
                print("Mark a centered HOVER, then teach at least one lowering step first.")
                continue
            back = list(reversed(trail))
            leg_ms = max(150, 8 * (len(trail) - 1))
            if 2 * leg_ms >= 1500:
                print("This return stroke exceeds the Mega heartbeat interval. Mark a closer HOVER to tap.")
                continue
            move(timed_path(back, max(600, leg_ms)), "AIM return along taught path", CONFIG)
            stroke = timed_path(trail, leg_ms) + timed_path(back, leg_ms)[1:]
            return stroke, {"aim_method": "observed joint positions", "taught_path_us": trail}
        if cmd == "UNDO":
            if len(trail) == 1:
                print("At the start of this set of nudges.")
                continue
            target = trail[-2]
            move([(0, *pose), (450, *target)], "AIM UNDO", CONFIG)
            trail.pop()
        elif cmd in JOGS:
            if marked and cmd not in ("LOWER", "FOLD"):
                print("Use LOWER or FOLD for this pitch stroke. Type AIM to realign the hover.")
                continue
            axis, step = JOGS[cmd]
            if fine:
                step = 4 if step > 0 else -4
            next_pulse = min(MAX_PULSE_US, max(MIN_PULSE_US, pose[axis] + step))
            if next_pulse == pose[axis]:
                print(f"The controller's pulse range ends at {next_pulse} us. UNDO reverses the last step.")
                continue
            target = (*pose[:axis], next_pulse, *pose[axis + 1:])
            move([(0, *pose), (450, *target)], f"AIM {cmd}", CONFIG)
            trail.append(target)
        else:
            print("Use BLUE, PURPLE, LIFT, LOWER, FOLD, OPEN, FINE, UNDO, HOVER, READY or Q.")
            continue
        pose = target
        print(f"Holding base {pose[0]}, shoulder {pose[1]}, elbow {pose[2]} us. Check the head over the bar.")
