# Xylophone rehearsal

The default program opens with the scale up and down and *Hot Cross Buns*, then plays the four selected songs. The preview uses the same note sequences and planned strike times as the player. [Listen to the rehearsal set](examples/presentation-preview/listen.html)

| Number | Piece | Strikes | Original | Flipped |
|---|---|---:|---:|---:|
| 1 | Scale up and down | 15 | 19 s | 19 s |
| 2 | Hot Cross Buns | 17 | 32 s | 32 s |
| 3 | Ode to Joy (opening theme) | 30 | 32 s | 30 s |
| 4 | Twinkle, Twinkle, Little Star | 42 | 51 s | 50 s |
| 5 | Mary Had a Little Lamb | 26 | 39 s | 38 s |
| 6 | Amazing Grace | 32 | 57 s | 57 s |

The six pieces take about 3 minutes 50 seconds of playing time in the original orientation and about 3 minutes 45 seconds when flipped. Allow extra time for the scan, transfers to the controller, and positioning between pieces. Each strike uses the calibrated downstroke and immediate rebound for that bar.

## Physical rehearsal on December 7, 2026

The operator confirmed the complete set in both orientations. Each run included 162 planned strikes across the up-and-down scale and five melodies. On the final original-orientation run, all eight bars rang going up and back and all six pieces sounded clean at playing speed. In the original orientation the camera recognized the row, but the first calibration missed. Testing one bar at a time established eight ringing strikes. Light red needed a deeper downstroke and dark red needed more reach to clear the white rail. The player allows extra travel time on the longer moves. [Original strike positions](examples/physical/presentation-original/notes.json)

## Run a rehearsal

1. Place the instrument in its marked footprint in either orientation. Keep the camera on the elbow and the bracket secured.
2. With the external servo supply off and USB connected, support the arm near the raised survey start. Close Arduino Serial Monitor so the rehearsal player can use COM3.
3. Double-click **PLAY-PRESENTATION.cmd**. Press Enter when the arm is supported and the supply is off. After **Hover ready** appears, clear your hands, switch the external supply on, and check that the head clears both white rails.
4. At the playback prompt, enter **3** for *Ode to Joy* alone, **3-6** for all four new songs, or **PLAY** for the complete set. Any individual number or consecutive range from the table also works. The camera checks the order of adjacent colors to select the physical calibration.
5. Watch the piece title in the live camera window. Listen for one ringing note per strike and check the head clears the rails during travel. Esc in the camera window interrupts playback. When the program finishes at the raised start, support the arm and switch the external supply off.
6. To rehearse the other orientation, turn the instrument 180° flat within the same footprint with external servo power off. Repeat from step 2. Each completed number has a separate file in `runs/presentation` with its title, notes, planned duration, and controller result.

## Course references

The elbow camera segments colors using thresholding, a method covered in the supplied Lecture 17, slide 2. The arm eases into and out of travel between taught joint positions, following the point-to-point trajectory planning described by Spong, Hutchinson and Vidyasagar in *Robot Dynamics and Control*, 2nd ed., §8.2. The calibration and rebound timings come from bench tests on this arm.
