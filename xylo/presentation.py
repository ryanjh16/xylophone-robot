"""Play the rehearsal set from the camera-selected physical calibration."""
import re
from datetime import datetime
from time import sleep

from . import aim
from .base_reference import open_port, play_frames
from .keyboard import COLORS, glide, make_performance, play
from .keyboard_demo import ROOT, score_for
from .live_view import LiveView
from .motion import read_score
from .orientation import observe
from .rig import read_json, save_json
from .transport import identify
from .vision import write_image


PHYSICAL = ROOT / "examples/physical"
PARK = read_json(PHYSICAL / "secured-bracket/dark-blue.json")["frames"][0][1:]
# Play the familiar opening pair before the four selected rehearsal songs.
REHEARSAL_SONGS = (
    ("Ode to Joy (opening theme)", "ode-to-joy-theme", 64),
    ("Twinkle, Twinkle, Little Star", "twinkle-twinkle", 60),
    ("Mary Had a Little Lamb", "mary-had-a-little-lamb", 50),
    ("Amazing Grace", "amazing-grace", 60),
)
PROGRAM = ("Scale up and down", "Hot Cross Buns", *(title for title, _, _ in REHEARSAL_SONGS))
PITCHES = dict(zip(("C5","D5","E5","F5","G5","A5","B5","C6"), COLORS, strict=True))


def calibration(direction):
    if direction == "flipped":
        return read_json(PHYSICAL / "flipped-scale/center-trim-pass.json")["notes"]
    if direction == "original":
        return read_json(PHYSICAL / "presentation-original/notes.json")["notes"]
    raise ValueError(f"No physical map for {direction}.")


def plan_song(notes, title, filename, tempo):
    score = [(PITCHES[p], beats) for p, beats in read_score(ROOT / "songs" / filename, None)]
    frames = make_performance(notes, score, tempo, fit_travel=True, compact=True)
    return dict(title=title, score=score, target_bpm=tempo, frames=frames,
                duration_ms=sum(f[0] for f in frames))


def piece(notes, index):
    if index >= 2:
        title, slug, tempo = REHEARSAL_SONGS[index - 2]
        return plan_song(notes, title, slug + ".csv", tempo)
    score = score_for(("SCALE", "SONG")[index])
    tempo = (48, 60)[index]
    frames = make_performance(notes, score, tempo, fit_travel=True)
    return dict(title=PROGRAM[index], score=score, target_bpm=tempo, frames=frames,
                duration_ms=sum(f[0] for f in frames))


def select_numbers(command):
    """Return zero-based indices for PLAY, a single number, or an inclusive range."""
    command = command.strip().upper()
    if command == "PLAY":
        return range(len(PROGRAM))
    selection = re.fullmatch(r"([1-9][0-9]?)(?:\s*-\s*([1-9][0-9]?))?", command)
    if selection:
        first = int(selection[1])
        last = int(selection[2] or first)
        if first <= last <= len(PROGRAM):
            return range(first - 1, last)
    raise ValueError(f"Choose PLAY, a number from 1 to {len(PROGRAM)}, or a range such as 3-6.")


def survey(camera, go, output):
    for base in (1342, 1360, 1425, 1485):
        go([base, *PARK[1:]])
        direction, colors, frame = observe(camera.read)
        if direction != "unknown":
            write_image(output / "survey.jpg", frame)
            save_json(output / "survey.json", dict(direction=direction, colors=colors, base=base))
            return direction
    raise ValueError("The camera could not see three ordered adjacent colors and a rail.")


def main():
    for i, title in enumerate(PROGRAM, 1):
        print(f"{i}. {title}")
    output = ROOT / "runs/presentation" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output.mkdir(parents=True, exist_ok=True)
    print("Use the marked footprint. Support the arm near the raised survey start, USB connected.")
    if input("When external servo power is OFF, press Enter to prepare, or Q to quit. ").strip():
        return
    pose = PARK.copy()
    cam = LiveView()
    try:
        with open_port("COM3") as io:
            identify(io)
            play_frames(io, aim.CONFIG, [[0, *pose], [200, *pose]])
            print("Hover ready. Clear hands, turn servo power ON and check clearance over both rails.")
            while True:
                command = input("When steady, enter PLAY for all, a song number, a range, or Q to quit. ")
                if command.strip().upper() in ("", "Q"):
                    return
                try:
                    selected = select_numbers(command)
                    break
                except ValueError as exc:
                    print(exc)

            def go(target):
                nonlocal pose
                if target != pose:
                    duration = max(450, 8 * max(abs(a-b) for a,b in zip(pose,target,strict=True)))
                    play(io, glide(pose, target, duration), lambda: cam.running)
                    pose = list(target)
                    sleep(.45)

            direction = survey(cam, go, output)
            notes = calibration(direction)
            numbers = [(i, piece(notes, i)) for i in selected]
            print(f"Camera detected {direction}.")
            for i, number in numbers:
                title, frames = number["title"], number["frames"]
                cam.label(title)
                go(frames[0][1:])
                print(f"Playing {title} ({number['duration_ms']/1000:.0f} s)", flush=True)
                play(io, frames, lambda: cam.running)
                pose = frames[-1][1:]
                save_json(output / f"{i+1}.json", dict(**number, direction=direction,
                          controller_status="completed"))
                sleep(1.5)
            go([pose[0], *PARK[1:]])
            go(PARK)
            print("Program finished at the raised start. Support the arm and switch external power OFF.")
    finally:
        cam.release()


if __name__ == "__main__":
    main()

