# Bench guide for the xylophone robot

Use the working course arm, its existing positional servos, a Mega 2560 with a PCA9685, a fixed USB camera, and the instrument's supplied mallet. Start with one clear note. Then find the bars by camera. Measure speed after the note sounds right.

## Day 1 · Arm, holder and rebound

### 1. Establish the sound reference

Set the xylophone on its own feet or frame. Keep the vibrating bars clear of clamps and reference markers. Choose one low, one middle and one high bar. At a fixed microphone position and recording gain, record at least five clean hand strikes on each. Tap the middle of each bar with the supplied mallet. Also listen to one strike followed by deliberately touching the bar with the head. The quick loss of vibration is the sound the mechanism must avoid. Record each bar in a separate WAV with at least a second between strikes and half a second of quiet before and after. Keep the deliberately damped example separate.

### 2. Make the holder

![Side view of the printed base, cap, flexible strip, and mallet during a strike](cad/strike-geometry.svg)

1. Print [the base](cad/base.stl) and [the cap](cad/cap.stl) flat on their largest planar faces, in millimeters. PLA or PETG with three perimeters is a starting point. The base measures 48 × 28 × 4 mm. The cap measures 13 × 28 × 3 mm. The holes are 3.4 mm nominal for M3 screws. Check actual fasteners and fit.
2. Fix the unused wrist axes mechanically. Remove the stock gripper if its weight is unnecessary and the team can restore it. Bolt the base to the forearm with the long slots running along the arm. The slot centers are 15 mm apart with a nominal 9–21 mm range of mounting-hole spacing. Measure your bracket first. Adjust the parameters in [the editable model](cad/mallet-holder.scad) if its pattern differs. Choose the base or cap in OpenSCAD, render with F6, then export STL.
3. Put an approximately 11 mm wide, 0.8 mm thick strip of flexible PET sheet between base and cap. Use two M3 bolts, washers and nuts at the outboard holes. Begin with about 25–30 mm of strip projecting beyond the base. These dimensions are starting settings. The printed pieces hold the spring. The separate plastic strip provides the spring action.
4. Fasten the mallet handle to the free end with two small ties and a thin rubber grip. Keep the handle clear of the fixed plate so the strip can bend vertically. Keep the head centered in the arm's vertical plane. Mark the insertion depth so the holder can be reassembled consistently.
5. Weigh the holder, mallet and supported links. At the farthest playable pose, estimate static torque at the shoulder and elbow by adding each supported mass times gravity times its horizontal moment arm. Use kilograms, 9.81 m/s² and meters. A 20 g holder at 0.20 m adds 0.039 N·m. Include distal servos in the load. Verify a loaded hover and repeated lifting within the installed servo's operating limits. If the label says MG996R, its published stall torque is about 1.08 N·m at 6 V. Use the actual servo's voltage and load ratings. [TowerPro MG996R data](https://towerpro.com.tw/product/mg996R/)

### 3. Measure the robot and electronics

Save the team's working sketch and angle-to-pulse calibration before loading the supplied sketch. Connect the Mega's SDA and SCL to the corresponding PCA9685 pins (Mega pins 20 and 21). Connect controller logic power to VCC and the separate rated servo supply to V+. Join the grounds. Use a supply sized for the installed servos and keep its disconnect accessible. Record the three channel numbers in yaw, shoulder, elbow order. The supplied sketch sets the whole PCA9685 to 50 Hz and writes only those three channels. Use a dedicated board or compatible existing channels. [Adafruit PCA9685 wiring guide](https://learn.adafruit.com/16-channel-pwm-servo-driver/hooking-it-up)

Run `python -m xylo init --out bench`. Edit `bench/rig.json`. The provided dimensions, pulse slopes and limits illustrate one geometry. Measurements for your own rig are essential.

| Field | Measurement or convention |
| --- | --- |
| Coordinate system | Origin on the base yaw axis at the selected height datum. +X points forward at zero yaw, +Y points to the left, +Z points up. All positions use mm. |
| `shoulder_z_mm`, `shoulder_radial_mm` | Height of the shoulder pivot and its forward offset from the base yaw axis. |
| `upper_mm`, `forearm_mm` | Shoulder-to-elbow and elbow-to-tool-mount distances between pivot or mounting centers. |
| `tool_forward_mm`, `tool_up_mm`, `head_radius_mm` | Offset from the forearm mounting point to the center of the unloaded mallet head, along and perpendicular to the forearm in its vertical plane. With the forearm horizontal these directions are forward and up. The radius converts center height to bottom-of-head height. |
| Joint angles | Shoulder = 0° when the upper link points horizontally outward. Elbow = 0° when both links are straight. Positive pitch is upward. A yaw error shifts every bar sideways. A pitch error changes both height and reach. |
| `reference_deg`, `reference_us`, `us_per_deg` | Use two measured poses from the known working controller. Compute slope as (pulse₂ − pulse₁)/(angle₂ − angle₁). Enter either calibration point as the reference. The slope can be negative. |
| `limits_deg`, `limits_us`, `max_deg_s` | Enter demonstrated joint travel, pulse limits and conservative loaded speeds. Each intermediate sample is checked. Measure speeds under the installed mallet load. |
| `elbow_branch`, `park_mm` | Use the sign of the bend of the effective elbow-to-head link in the working pose. Choose a park above travel height, with the arm clear of the bars and camera marks. Mark the physical park pose. |
| `bars`, `plane_z_mm`, `frame_top_z_mm` | Enter the actual notes in low-to-high order, bar-top heights, nominal bar plane, and the highest rail or retaining pin. Level the single-row instrument. The planar scan checks per-bar height against the configured tolerance. |
| `pca9685` | The usual address is 64 (0x40). The oscillator entry is in kHz. The example uses 25000. Match the pulse convention of the working controller and check pulse width if the measured pose differs. |

The geometry assumes a base yaw axis and two parallel pitch axes with a centered mallet. A shoulder displaced sideways from that plane or a coupled linkage needs its geometry incorporated before use. For the stated design the yaw is atan2(y,x). In the yaw plane the remaining problem is a two-link triangle. The code uses the law of cosines for the effective elbow angle, then subtracts the fixed mallet offset angle to recover the joint angle. It checks the same elbow branch throughout the song. See Spong, Hutchinson and Vidyasagar, *Robot Dynamics and Control*, 2nd ed., supplied PDF, §4.3, pp. 88–91. The course arm and controller are listed in Lecture 1, slides 22–23.

### 4. Rehearse a single strike

Use the working setup to establish the marked park pose. The Mega has no joint readback. The sketch's first output on RUN is the park pulse triple, so physically support the arm at that pose during controller changes. A stopped run can end partway through a move. Restore the marked park before restarting. Open `firmware/XylophonePlayer/XylophonePlayer.ino` in the Arduino IDE, select **Arduino Mega or Mega 2560**, and upload to the identified board. Run `python -m xylo ports` to see its port.

Measure the selected bar center in robot coordinates. The following values and COM port illustrate the command shape. Substitute your own measured X, Y, note and port.

```powershell
python -m xylo tap --rig bench/rig.json --note E5 --xy 155 -30 --count 1 --hover-only --out runs/one-hover
```

Check the displayed park angles and pulse widths against the known working controller and inspect the preview. Once the measurements and limits agree, set `hardware_calibrated` to `true`. Run the same command with `--port COM4` to rehearse the hover. Then run one stroke by removing `--hover-only`. Observe the first strike from the side before requesting ten repetitions. The unflexed head should stay above the surface at the bottom of the commanded stroke.

| Observation | Adjustment and reason |
| --- | --- |
| Clear miss | Begin with a few millimeters of static braking gap. Reduce `brake_gap_mm` by about 1 mm per trial until head inertia carries it into the bar. Recheck measured height if contact varies widely. |
| Short, muted sound or head pressing against bar | Increase the braking gap. Check for sag, bracket contact or pin contact. The upstroke begins as soon as the downstroke ends. |
| Two taps from one command | Shorten the free span or add a small damping pad at the clamp. Check slow-motion video for a second contact. |
| Clear single tap, wrong loudness | Adjust `down_ms` in small steps to change tip speed. A shorter downstroke is faster. Recheck separation and the impact delay. Select the gentlest repeatable strike that rings. |

The rebound is a mechanical effect. The planner moves the *unflexed* head to a braking height and immediately lifts. The flexible strip lets the moving head complete a brief contact independently. A published marimba robot tested this effect and found that excessive braking clearance could miss the bar. [University of Hamburg MarimbaBot, hardware and strike experiments](https://tams.informatik.uni-hamburg.de/lehre/2023ss/projekt/ir/doc/marimbabot-report.pdf)

## Day 2 · Find the instrument and play a scale

1. Fix the camera above the work area. Fix printed markers **0, 1, 2, 3** around the reachable playing area in perimeter order. Place marker **4** at a separate measured point, preferably between the perimeter and the instrument. All five stay fixed to the robot's base fixture. Use risers to put their faces at the height of the bars. Put **23** beside or just beyond the lowest bar, on the movable instrument frame. Keep the tags' white borders clear.
2. Measure the XY center of each fixed marker in robot coordinates and enter the five pairs in `reference_xy_mm` in ID order. Set `check_tolerance_mm` at or below one-quarter of the narrowest bar width. Four marks fit the mapping. The fifth tests it independently. The robot checks all five again on every scan.
3. Measure the bar width, length and center spacing ranges. Set `short_side_mm`, `long_side_mm` and `pitch_mm` to include measurement and image tolerances. The default color mask selects colored bars by saturation and brightness. Use diffuse, steady lighting. In each scan directory, inspect `camera.png`, `mask.png` and `detected-bars.png`.
4. If reflected light or unpainted bars defeat color detection, put one saturated matte dot on the frame beside each bar. Set `mode` to `dots`, set HSV bounds for that color, and change both short/long size ranges to match the dots. Enter each dot-to-striking-center `mark_offset_mm` in the row coordinate system. The first component points toward higher notes. The second points 90° counterclockwise from that direction viewed from above. Measure offsets in millimeters. Keep the dots at the calibrated height.
5. Run these commands with your measured configuration. Move the xylophone sideways and rotate it slightly between scans. Use a new output directory each time. The low-end marker moves with it. Check all bar labels and dry-run centers at three reachable placements.

```powershell
python -m xylo calibrate --rig bench/rig.json --camera 0 --out bench/camera.json
python -m xylo scan --rig bench/rig.json --camera 0 --calibration bench/camera.json --out runs/placement1
python -m xylo plan --rig bench/rig.json --scan runs/placement1/scan.json --song scale --bpm 60 --hover-only --out runs/scale-plan
python -m xylo play --rig bench/rig.json --camera 0 --calibration bench/camera.json --port COM4 --song scale --bpm 60 --hover-only --out runs/scale-hover
```

Watch both end bars during the hover pass. The software checks the head path. Visually check the shaft, links and brackets against the pins and frame along every traverse. Then repeat the last command without `--hover-only` to play the scale. Every physical `play` takes a fresh scan before loading the performance. Keep the instrument and camera stationary during the song. Any failed scan produces an invalid map and the player stops before loading a song.

The camera converts plane coordinates to image pixels. For a flat playing surface the inverse mapping sends image centers back to physical positions. The software finds colored components, transforms their outlines to millimeters, computes their centroids and orders the centers along the row. See the supplied textbook, §§6.2–6.5, pp. 134–149, and Lecture 17, slides 2 and 22–23. [OpenCV planar homography tutorial](https://docs.opencv.org/4.x/d9/dab/tutorial_homography.html)

## Day 3 · Measure timing and record the result

**Set strike strength first, then change BPM.** The firmware's built-in LED flashes at the start of RUN. Film the LED and mallet together with a phone in slow motion. `onsets.csv` gives each downstroke's start and intended impact time relative to that flash. Measure visible impact time minus scheduled downstroke start across several taps. Put the median in `impact_lag_ms`. A springy head can land just after the arm has started to lift. The scheduler supports that delay through the end of the return stroke.

Use `repeat`, `adjacent` and `leap` at increasing BPM. Film enough cycles to see the lift, move, settle, and next downstroke. Enter conservative minimum reliable impact-to-impact intervals in `measured_cycle_ms` for each tested transition class. A new test BPM must fit both the commanded motion and these measured limits. A single long jump can limit an entire score. With a 400 ms move cycle, the ceiling for eighth notes is 30,000/400 = **75 BPM** before working margin. Use `--fit-tempo` for uniform slowing when the requested tempo is infeasible. The onset deadline is always computed from the beat count. See the supplied textbook, Chapter 8, pp. 175–184.

```powershell
python -m xylo play --rig bench/rig.json --calibration bench/camera.json --camera 0 --port COM4 --song buns --bpm 60 --out runs/song60
python -m xylo play --rig bench/rig.json --calibration bench/camera.json --camera 0 --port COM4 --song buns --bpm 90 --out runs/song90
python -m xylo timing --rig bench/rig.json --plan runs/song90/trajectory.json --wav bench/take90.wav --out runs/song90/timing.json
python -m xylo ring --hand bench/hand-G5.wav --robot bench/robot-G5.wav --out runs/ring-G5.json
```

Record WAV with a fixed mic, fixed gain, no metronome in the recording and a quiet lead-in. The timing tool aligns the first acoustic attack to the first intended note. It estimates tempo from matched audible attacks, identifies pitch, and reports missed and extra attacks plus onset errors. If a toy is detuned, enter a measured fundamental in `measured_hz` for each item in `bars`. Listen to flagged notes, especially when servo noise is audible. For ring tests the tool looks for single-attack candidates and a sustained 20 dB drop from the envelope peak. It compares taps within 3 dB of the hand-reference median. Use `--hz` with the measured fundamental to isolate the bar from motor noise. Close double hits still need side-view footage.

| Evidence to collect | Target for the team |
| --- | --- |
| Camera | Correct note order and hover placement on three repositionings. Check physical center error against one-quarter of the narrowest bar width. |
| Sound | Five usable hand taps and ten robot taps on each of three bars. At least nine clean robot strikes per bar, visible separation, median matched decay at least 80% of the hand reference. Record a second set if fewer than five hand recordings match the reference level. |
| Tempo | Three takes at the demonstration tempo. At least 95% correct pitches and 95% of expected onsets within ±50 ms after the first-note alignment. Report actual fitted BPM and extra or missed attacks. |
| Presentation | Record the moved instrument, detected note labels, one slow-motion rebound and an uninterrupted song with original audio. Show one measured sound comparison and the fastest tempo passing the tests. Keep the video within five minutes. |

For a two-person team, one member can tune the holder and motion while the other sets up vision and hand-tap recordings. At the end of Day 1, film the first clean single note. At the end of Day 2, film the first successful scale. Keep the best complete song before testing higher speeds. The assignment's earlier robotic drummer experienced wrist gear damage during filming. See the supplied *Final Project Assignment*, pp. 1–3.

### Controller behavior during a bench run

Each `plan`, `tap` or `play` writes `joint-commands.csv` with the event time, position of the unloaded mallet, three commanded angles and three transmitted pulse widths. A hover-only trajectory lists just the hover poses. The pulses in a host-only plan are the values it would send. A physical run records `controller_completed` in `execution.json` after the Mega replies DONE. Record the audible strike separately. [Physical run record](examples/physical/README.md)

The host checks joint angle limits, pulse bounds, sampled joint speeds and travel clearance. The Mega accepts a complete buffer of up to 640 frames, then executes it on its own clock. The built-in LED supplies the start reference. Ctrl+C requests a stop. Loss of host heartbeat for 1.5 seconds stops further motion and holds the last commanded position. A power loss can release a gravity-loaded arm. After any interruption, inspect and restore the marked park pose before a new RUN. Contact timing, the passive spring response, and available torque are verified on the physical instrument.
