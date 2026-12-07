# Spring mallet holder for a three-axis xylophone robot

## Description for Thingiverse

This two-piece mount attaches the instrument's own mallet to a robot forearm. The slotted base bolts to the forearm. A removable cap clamps a replaceable strip of PET sheet to the base. When the arm brakes just above a xylophone bar, the mallet's inertia can flex the strip through the remaining gap. The return stroke lifts the head so the bar can ring. The two STLs show the current design. Physical fit and rebound on the assembled arm still need a bench check.

**Files for the listing**

| File | Use |
| --- | --- |
| `base.stl` | Slotted forearm plate, 48 × 28 × 4 mm |
| `cap.stl` | Spring clamp, 13 × 28 × 3 mm |
| `mallet-holder.scad` | Editable OpenSCAD source for both parts |
| `holder-preview.png` | Exploded CAD view of the two printable parts |
| `strike-geometry.svg` | Side view showing the separate strip and mallet |

**Print and assembly**

1. Measure the forearm mounting-hole spacing. The two slots have centers 15 mm apart, with about 9–21 mm of available hole spacing for the nominal design. Adjust the source if needed. All dimensions are in millimeters.
2. Print both parts flat on their largest faces. PLA or PETG with three perimeters is a starting setting. Holes are 3.4 mm nominal for M3 hardware. Select screw lengths for your bracket, washers and nuts.
3. Bolt the base to the arm. Clamp a separate PET strip between the cap and base with two M3 bolts, washers and nuts. Begin with roughly 11 mm wide, 0.8 mm thick sheet and a 25–30 mm projection beyond the end of the base. Fasten the mallet handle to the strip with two small ties over a piece of rubber for grip.
4. With the instrument stationary, check that the unloaded head clears the bar at the lowest commanded pose. Test one slow strike on the middle of the bar. Adjust the free strip length and stroke timing one at a time. Compare the ring with a hand tap on the same bar.

Suggested category: Robotics. Suggested tags: xylophone, robot arm, mallet, percussion, spring clamp, OpenSCAD.

## Team publication note

Measure the actual plate, slot spacing, free strip length and fasteners. If the team altered the parts, update the editable dimensions, regenerate the two STLs and replace the illustration before describing the upload as the as-built design. Add a photo of the mounted hardware and a short observed result once available. Choose the team's intended license in the publication form.
