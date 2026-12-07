# Robotics final project handoff

**Course team** · Two to four members confirmed. Enter the names for the opening slide here: ____________________________.  
**Topic** · Three-degree-of-freedom xylophone player. Topic approval confirmed by the team.

## The first physical strike

1. Connect the arm's controller by a data-capable USB cable. From this project folder run `python -m xylo ports`. Record the port it lists and back up the working servo sketch and calibration. The supplied controller sketch targets the Arduino Mega 2560 and a PCA9685. Check the installed controller and driver before uploading.
2. Open `bench/rig.json`. This private copy contains starting values with hardware disabled. Follow sections 2 and 3 of BENCH.md to measure the links, mallet offset, three servo channels and signed pulse slopes, working limits, park, bar heights and clearance. Measure one middle bar's center from the base. Use its configured note name. Check the physical holder's bolt pattern against the STL and mark the actual strip extension.
3. From the project folder in PowerShell, enter the readings. With your Python environment active, run these lines. Use a new take folder for each repeat.

```powershell
$note = Read-Host 'Measured note name from bench/rig.json'
$xmm = Read-Host 'Bar center X in millimeters'
$ymm = Read-Host 'Bar center Y in millimeters'
python -m xylo tap --rig bench/rig.json --note $note --xy $xmm $ymm --count 1 --hover-only --out runs/first-plan
```

4. Open `runs/first-plan/preview.html` and check the park angles and pulse widths against the working controller. Once the actual rig is measured and the assembly is supported at its marked park, enable `hardware_calibrated` in the private config. Confirm a hover first. Have an observer watch the arm and striker during each movement.

```powershell
$robotPort = Read-Host 'USB port reported by xylo ports'
python -m xylo tap --rig bench/rig.json --note $note --xy $xmm $ymm --count 1 --hover-only --port $robotPort --out runs/first-hover
```

5. Record a hand tap on that bar, then start the side-view recording and run the single tap below. Listen for one ringing note and watch the mallet leave the bar. Use BENCH.md's observation table to adjust the strip or stroke. Successful USB execution alone cannot establish the contact or the sound.

```powershell
python -m xylo tap --rig bench/rig.json --note $note --xy $xmm $ymm --count 1 --port $robotPort --out runs/first-strike
```

6. After the one-bar test, perform the three camera placements and a 60 BPM scale and melody. Try 90 BPM after the worst transition fits the available time. Save the real scan, controller receipt, joint table and sound results from the same take. Fill the observation table in `examples/physical/README.md`.

## Submission check

| Course item | Status and evidence |
| --- | --- |
| Team of 2–4 and approved topic | Team and topic confirmed. Enter presenting names on the title slide. |
| Robot uses 3 or more DOF | Assembled arm reported. Show base yaw, shoulder pitch and elbow pitch; show the measured run's commanded joint table alongside the arm. |
| Programmed task | The team rehearsed the scale and five melodies on the physical robot in both orientations. The operator confirmed both complete sets sounded clean. [Set list, timings, and rehearsal results](PRESENTATION.md) |
| 3D design on Thingiverse | Upload the as-built base, cap, editable source and image from `cad/`. Paste the actual public listing URL here: __________________. |
| Code on GitHub | [ryanjh16/xylophone-robot](https://github.com/ryanjh16/xylophone-robot) contains the course code, firmware, and rehearsal guide. |
| Team video | Team handles the YouTube submission. The assignment caps it at five minutes. Paste the team's link here: __________________. |
| Expert evaluation | Rehearse five minutes speaking and five minutes of questions. The live deck has five timed slides and one discussion slide. |
| Submission | Assignment lists December 14, 10:00 p.m. for submission and December 15, 8:00 a.m. for presentations. |

**Course references** · ECE 5330/6311, *Final Project Assignment*, pp. 1–3. Spong, Hutchinson and Vidyasagar, *Robot Dynamics and Control*, 2nd ed., §4.3, pp. 88–91 for inverse kinematics, §§6.2–6.5, pp. 134–149 for vision, and Chapter 8, pp. 175–184 for trajectory timing. Lecture 17, slides 2 and 22–23 cover the camera method.
