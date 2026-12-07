// Adjustable holder for a replaceable flat spring and the instrument's mallet.
// Dimensions are millimeters. Choose "base" or "cap" to export a printable part.
part = "assembly";
plate_length = 48;
plate_width = 28;
base_thickness = 4;
cap_thickness = 3;
cap_length = 13;
clamp_x = 40;
clamp_bolt_spacing = 19;
mount_slot_centers = [9, 24];
slot_travel = 6;
bolt_diameter = 3.4;
strip_width = 11;
strip_thickness = 0.8;
free_strip_length = 27;
$fn = 48;

assert(clamp_bolt_spacing > strip_width + bolt_diameter);
assert(plate_width > clamp_bolt_spacing + bolt_diameter + 2);
assert(clamp_x + cap_length/2 <= plate_length);
assert(clamp_x - cap_length/2 > max(mount_slot_centers) + (slot_travel + bolt_diameter)/2);
assert(min(mount_slot_centers) > (slot_travel + bolt_diameter)/2);
assert(part == "base" || part == "cap" || part == "assembly");

module plate(length, width, height) {
    radius = 2;
    hull() for (x = [radius, length-radius], y = [-width/2+radius, width/2-radius])
        translate([x,y,0]) cylinder(r=radius,h=height);
}

module drill(x, y, h) {
    translate([x,y,-1]) cylinder(d=bolt_diameter,h=h+2);
}

module cap() {
    difference() {
        plate(cap_length,plate_width,cap_thickness);
        for (y = [-clamp_bolt_spacing/2,clamp_bolt_spacing/2]) drill(cap_length/2,y,cap_thickness);
    }
}

module base() {
    difference() {
        plate(plate_length,plate_width,base_thickness);
        for (x = mount_slot_centers)
            hull() for (d = [-slot_travel/2,slot_travel/2]) drill(x+d,0,base_thickness);
        for (y = [-clamp_bolt_spacing/2,clamp_bolt_spacing/2]) drill(clamp_x,y,base_thickness);
    }
}

if (part == "base") base();
if (part == "cap") cap();
if (part == "assembly") {
    color("SlateGray") base();
    color("DarkOrange") translate([clamp_x-cap_length/2,0,base_thickness+strip_thickness]) cap();
    // Preview the separate flexible strip; manufacture it from sheet stock.
    %translate([clamp_x-cap_length/2,-strip_width/2,base_thickness])
        cube([plate_length-(clamp_x-cap_length/2)+free_strip_length,strip_width,strip_thickness]);
}
