# Three-axis xylophone player

The course arm plays an eight-bar xylophone with base yaw, shoulder pitch (A) and elbow pitch (B). Its elbow-mounted camera reads the order of adjacent colors at startup and selects the taught positions for the instrument's original or flipped orientation. The mallet returns to hover immediately after each strike so the bar can ring.

## Play the presentation set

1. On Windows with Python 3.11 or later, open a terminal in the project folder and run the setup commands below.
2. Open the [Arduino sketch](firmware/XylophonePlayer/XylophonePlayer.ino) to prepare a new Mega. The already-programmed course robot can go straight to rehearsal.
3. Follow the [rehearsal guide](PRESENTATION.md) for the marked instrument position, power sequence, and song selection. Double-click **PLAY-PRESENTATION.cmd** to start. The guide links to a synthesized audio preview of each piece.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

## Simulation and design

**Open [the interactive motion preview](examples/demo/preview.html)** in a browser. Press **Play** for the 17-note “Hot Cross Buns” arrangement. **Synthesized notes** lets you hear the score. The displayed joint angles come from the same pulse trajectory sent to the Mega. The camera input in this example is synthetic. Physical tone, rebound, and playing speed require bench measurements.

| Open | Use |
| --- | --- |
| [Three-day bench guide](BENCH.md) | Fit the holder, measure the arm, calibrate the camera, tune a strike and evaluate recordings |
| [Base STL](cad/base.stl), [cap STL](cad/cap.stl), [editable OpenSCAD](cad/mallet-holder.scad) | Print both parts and adjust the bolt pattern for the actual bracket |
| [Printable camera markers](cad/printable-markers.html) | Print at 100% and measure the 50 mm scale |
| [Arduino sketch](firmware/XylophonePlayer/XylophonePlayer.ino) | Run three timed servo channels on a Mega 2560 and PCA9685 |
| [Annotated simulated frame](examples/demo/detected-bars.png) · [simulation measurements](examples/demo/results.json) | Inspect detected note names and positioning error at three placements |
| [Commanded joint angles and pulses](examples/demo/joint-commands.csv) | Compare the hover, braking and return poses for each note in the sample |
| [Physical run record](examples/physical/README.md) | Record actual strikes, ringing time and audible tempo on the assembled arm |
| [Thingiverse listing and upload files](cad/thingiverse.md) | Find dimensions, assembly steps, editable source and the CAD preview |
| [25-second simulation clip with audio](examples/demo/simulated-performance.mp4) | Hear the 90 BPM arrangement and see the overhead and side views |

## Run the offline demonstration

Use Python 3.10 or newer. These commands are for PowerShell, run from the extracted project folder.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m xylo demo --out runs/demo --bpm 90
Start-Process .\runs\demo\preview.html
```

The demo renders three instrument placements, finds each bar in the camera images, solves inverse kinematics, checks joint speeds and limits, and schedules all impacts. The example has eight bars, C5 through C6. Each placement recovered eight centers. The largest center error was **0.29 mm on the generated images**. The quarter-note arrangement at 90 BPM uses **311 frames** and takes **22.465 s** including approach and return. See the actual [planned note times](examples/demo/onsets.csv).

To rehearse the camera and planner as separate commands, use the included frame. Replace `python` below with `.\.venv\Scripts\python.exe` when the environment is inactive. On macOS and Linux the environment interpreter is `.venv/bin/python`.

```powershell
python -m xylo calibrate --rig config/example.json --image examples/demo/camera.png --out runs/offline-cal.json
python -m xylo scan --rig config/example.json --calibration runs/offline-cal.json --image examples/demo/camera.png --out runs/offline-scan
python -m xylo plan --rig config/example.json --scan runs/offline-scan/scan.json --song buns --bpm 60 --out runs/offline-60
python -m xylo plan --rig config/example.json --scan runs/offline-scan/scan.json --song buns --bpm 90 --out runs/offline-90
```

## Songs and hardware entry points

A score is a CSV with the columns `note,beats`. Use the note spelling from the rig, including the octave when available. `REST` inserts a rest. Durations accept decimals and fractions such as `0.5` or `1/2`. The tempo is in quarter-note beats per minute.

| Song argument | Behavior |
| --- | --- |
| `buns` | “Hot Cross Buns” transposed to the first three configured notes, in a quarter-note arrangement |
| `buns-eighths` | The same melody with half the beat durations, for a faster test |
| `scale` | All configured bars from low to high |
| `repeat`, `adjacent`, `leap` | Ten quarter-note impacts on one bar, alternating two neighbors, or alternating the two ends |
| A CSV path | Play the supplied score, including rests and repeated notes |

Use `python -m xylo init --out bench` to make a writable rig configuration. The [bench guide](BENCH.md) explains every measurement. `tap` runs the one-bar experiment, `play` takes a fresh live scan and runs a score, `timing` measures pitch and audible tempo from a WAV, and `ring` compares a hand tap with a robot tap. Use a distinct output directory per take. `python -m xylo --help` lists the commands.

## Implementation and verification

The laptop runs color segmentation, connected-component geometry, camera-to-robot mapping, inverse kinematics and score planning. The Mega buffers the whole performance before starting a board-clock timeline. The Arduino code uses the standard Wire library. An external servo supply and a common ground provide the servo power path.

```powershell
python -m unittest discover -s tests -v
arduino-cli compile --fqbn arduino:avr:mega firmware/XylophonePlayer
```

The tests cover camera motion and missing bars, signed servo calibration, reachability, timed rests, tempo limits, substituted or missed notes, and shortened decay. A native test runs the actual sketch with a simulated clock and I²C bus. These commands repeat that replay with a C++17 compiler.

```sh
c++ -std=c++17 -Itests/firmware tests/firmware/replay.cpp -o replay
python tests/firmware/transcript.py > trajectory.txt
./replay trajectory.txt
```

In Windows PowerShell, use `python tests/firmware/transcript.py | Set-Content -Encoding ascii trajectory.txt` for that text file. The native replay exercises partial uploads, invalid pulses, stop and hold, heartbeat loss, I²C errors, and return to park. Both STL exports were checked as single watertight solids. The bench guide gives the physical acceptance tests.

## Course deliverables

The assignment specifies a team of 2–4, at least three DOF, the 3D design on Thingiverse, code on GitHub or MATLAB Central, and a YouTube video of at most five minutes. It lists **December 14 at 10:00 p.m.** for submission and **December 15 at 8:00 a.m.** for presentations, with five minutes to present and five for questions. Export the two STLs using the bolt pattern your team actually used. Include the measured rig configuration and demonstration results with the code. The local preview is for rehearsal. Use original audio and footage from the team's instrument in the submission. See ECE 5330/6311, *Final Project Assignment*, pp. 1–3.

For AI-assisted project work, the selected settings are GPT-6.2 Astra at Max for checking geometry and at High for implementation and debugging. Playback is fully local and deterministic.
