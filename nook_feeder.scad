// Nook-style house bird feeder with a detachable camera pod
// Footprint/size modelled on the Birdbuddy Nook (150 W x 158 D x 177 H mm).
//
// Coordinates: X = width, Y = depth (0 = back wall, +Y = front/perch), Z = up.
//
// Parts (set `part` or use the STL export targets in build.sh):
//   body      - floor, side walls, gabled back wall, sloped hopper floor, front feeding tray
//   roof      - gabled roof with two press-to-release snap buttons (one per side)
//   window    - clear front hopper window with integrated camera dock (bayonet cup)
//   pod       - camera pod shell (bayonets into the window dock)
//   faceplate - pod front with FOV-matched lens aperture and tilted Camera Module 3 standoffs
//   sled      - slide-in tray for a Raspberry Pi Zero 2 W inside the pod
//   perch     - clip-on perch bar
//   polemount - 1" pole socket flange (screws into heat-set inserts under body)
//   assembly  - everything together for preview
//   exploded  - everything pulled apart for preview

part = "assembly";

$fn = 64;

/* ---------- Main dimensions ---------- */
W        = 150;     // outer width
D        = 135;     // body depth (perch adds ~20)
side_h   = 105;     // side wall height
wall     = 2.4;     // wall thickness
floor_t  = 3;       // floor thickness
pitch    = 40;      // roof pitch (deg)
k        = tan(pitch);

/* ---------- Hopper / window ---------- */
win_y      = 95;    // back face of window groove
win_t      = 3;     // window thickness
seed_gap   = 12;    // gap under window where seed flows into tray
win_z0     = floor_t + seed_gap;
groove_d   = 1.4;   // groove depth into each side wall
groove_w   = win_t + 0.5;
slope_rise = 35;    // hopper floor rise at back wall
clr        = 0.3;   // general fit clearance
drain_d    = 1.0;   // tray drain hole diameter (must stay smaller than the smallest seed)

/* ---------- Tray / perch ---------- */
lip_h      = 13;    // tray front lip height (from z=0)
lip_t      = 3;
perch_peg_d = 5;
perch_peg_x = 55;   // perch peg positions ±X
perch_bar_d = 7;

/* ---------- Roof ---------- */
roof_t     = 3;
eave       = 7;     // overhang past side walls
roof_y0    = -3;    // roof back edge
roof_y1    = 160;   // roof front edge (overhangs the tray lip at y=D by 25 mm so rain stays off the seed)
eyelet_y   = 50;    // hanging eyelet position (set from the body, not the roof front edge, to stay over the centre of mass)
eyelet_len = 20;    // eyelet length along the ridge
eyelet_w   = 16;    // eyelet width across the ridge
eyelet_h   = 12;    // bore centre height above the ridge
eyelet_bore = 7;
snap_y     = 58;    // Y position of release buttons
snap_z     = 93;    // Z of button centre
btn_d      = 7;     // button (peg) diameter
arm_t      = 2;
arm_w      = 12;
arm_z0     = 84;    // bottom of snap arm
hang_eyelet = true;

/* ---------- Camera dock / pod ---------- */
// The pod holds a Raspberry Pi Zero 2 W lying flat on a slide-in sled, with a
// Camera Module 3 screwed to the faceplate in front of it. The Pi runs along the
// pod axis, so the pod is a long, thin tube that reaches back to the hopper's
// back wall. It is raised so the dock cup clears the sloped hopper floor.
cam_z      = 72;    // dock centre height (dock cup must clear the sloped hopper floor at the back)
pod_od     = 56;    // wide enough for the Pi plus a USB plug beside it
pod_wall   = 2;
pod_id     = pod_od - 2*pod_wall;
pod_len    = 91;    // barrel length behind the front ring (Pi + camera + ribbon loop)
pod_ring_od = pod_od + 12;   // front ring diameter
pod_ring_t  = 5;
cup_id     = pod_od + 1;
cup_wall   = 4;
cup_depth  = pod_len + 1;
lug_w      = 8;     // bayonet lug width (circumferential, mm)
lug_w_key  = 14;    // one wider lug, so the pod only locks with the camera upright
lug_h      = 1.8;   // radial height
lug_t      = 3;     // axial thickness
lug_pos    = 6;     // lug distance behind pod flange
lug_turn   = 30;    // clockwise twist (seen from the front) to lock
cable_passthrough = true;  // tube from dock to back wall for a power cable
cable_id   = 14;    // passes a USB-C plug overmold (~12.5 x 6.5 mm, up to ~13.5 wide)
cable_od   = 19;

/* ---------- Raspberry Pi Camera Module 3 ---------- */
// From the Camera Module 3 product brief (Raspberry Pi Ltd).
//                          standard        wide
//   focal length           4.74 mm         2.75 mm
//   aperture               f/1.8           f/2.2
//   FOV H x V (diag)       66 x 41 (75)    102 x 67 (120)
//   focus range            10 cm - inf     5 cm - inf
// A bird on the perch is only ~6 cm from the lens, so only the Wide can focus
// on it. With the standard lens, the near-focus limit (10 cm) is far behind the
// bird and its 41 deg vertical view only covers a slice of it.
cam_variant = "wide";            // "wide" (recommended) or "standard"
cam_wide    = cam_variant == "wide";
cam_focal   = cam_wide ? 2.75 : 4.74;
cam_hfov    = cam_wide ? 102 : 66;
cam_vfov    = cam_wide ? 67 : 41;
cam_min_focus = cam_wide ? 50 : 100;   // mm
// Mechanical numbers measured from Raspberry Pi's official STEP models
// (RP-008154-DS-1, Camera_module_3_{std,wide}_model_simple.stp).
cam_lens_h  = cam_wide ? 8.07 : 6.91;  // PCB front face -> lens front
cam_sq_h    = 4.9;      // square AF/holder block (10.8-10.9 sq) height above the PCB
cam_barrel_h = cam_lens_h - cam_sq_h;  // round lens body above the square block
cam_barrel_d = 8.5;
cam_housing = 11.4;     // clearance for the square block
cam_pcb     = [25, 23.862, 0.75];
cam_back    = 2.6;      // FPC connector on the back, along the bottom edge
cam_top     = 14.4;     // lens centre below the PCB top edge (9.46 above the connector edge)
// M2 (ø2.2) holes relative to the lens centre, +y = image up (ribbon exits the bottom).
// 21 x 12.5 pattern; the lower pair is level with the lens.
cam_holes   = [[-10.5, 12.4], [10.5, 12.4], [-10.5, -0.1], [10.5, -0.1]];
cam_fov_margin = 4;     // extra half-angle on the faceplate aperture (deg)

// Aim: the camera tilts down toward a bird standing on the perch.
perch_reach = 32;                       // perch bar distance in front of the tray lip
cam_target  = [D + perch_reach - 8, lip_h + 6 + 30];   // [y, z] centre of a perched bird
cam_lens_pos = [win_y + win_t + pod_ring_t, cam_z];    // [y, z] of the lens (approx.)
cam_tilt    = atan2(cam_lens_pos[1] - cam_target[1], cam_target[0] - cam_lens_pos[0]);
cam_subject_dist = norm(cam_target - cam_lens_pos);

/* ---------- Faceplate ---------- */
face_t     = 2.5;
cam_standoff_d = 4.5;
// lens front just behind the outer face, even at the top edge of the tilted barrel
lens_setback = 0.5 + (cam_barrel_d/2 + 0.6) * sin(cam_tilt);
face_screw_rr = (pod_id/2 + (pod_ring_od - 6)/2) / 2;   // radius of the 3 faceplate screws

/* ---------- Pi Zero 2 W + sled (pod coords: +Y = down, -Z = into the feeder) ---------- */
pi_size    = [30, 65, 1.0];   // width, length, PCB thickness
pi_holes   = [[-11.5, 3.5], [11.5, 3.5], [-11.5, 61.5], [11.5, 61.5]];   // M2.5, from the CSI-connector end
pi_top_h   = 3.4;     // tallest top-side parts (mini HDMI)
pi_sd      = 2.5;     // microSD card overhang at the back end
pi_front_z = -21;     // CSI-connector end of the Pi (leaves room for the ribbon loop)
sled_y     = 12;      // underside of the sled plate (below the pod axis)
sled_t     = 1.6;
// widest flat sled that fits the round bore at the sled plane, leaving 0.5 mm each side
sled_w     = 2*floor(sqrt(pow(pod_id/2, 2) - pow(sled_y, 2)) - 0.5);
sled_standoff = 3;
sled_front_z = pi_front_z - 1.5;
sled_len   = pod_len - pod_wall + sled_front_z - 0.5;  // back end stops at the pod back wall
rail_x     = sled_w/2 - 2.5;    // inner edge of the sled rails (sled edges ride 2.5 mm into them)
pi_x       = -7;      // Pi shifted away from its port edge (+X) to make room for the power plug
// Power: micro-USB PWR port, 11 mm behind the CSI end on the +X edge. Room is left beside the
// Pi for a 90-degree USB-C (female) to micro-USB adapter, with the USB-C cable's plug running
// back along the Pi's +X edge to the cable hole in the pod back.
usb_port_z = pi_front_z - 11;   // PWR port centre (pod coords)
usb_env    = [14, 7, 13];       // plug/adapter envelope beside the Pi edge: X reach, Y thickness, Z width
pi_y_bot   = sled_y - sled_t - sled_standoff;   // Pi PCB underside
show_electronics = true;   // ghost camera + Pi in assembly views

/* ---------- Pole mount ---------- */
pm_size    = 60;
pm_t       = 5;
pm_holes   = 46;    // hole spacing (square)
pm_center_y = 55;   // Y of mount pattern under body
pole_d     = 26.2;  // pole socket inner diameter (1" pole)
pm_sock_h  = 40;
insert_d   = 5.6;   // M4 heat-set insert hole
insert_depth = 8;
screw_d    = 4.4;

eps = 0.01;

/* ================= Helpers ================= */
function roof_bottom(x) = side_h + (W/2 - abs(x)) * k;   // underside of roof

module gable_profile(extra=0) {
    // house-shaped outline in XZ, used for the back wall
    polygon([[-W/2,0],[W/2,0],[W/2,side_h],[0,roof_bottom(0)],[-W/2,side_h]]);
}

module hopper_slope() {
    // solid wedge sloping seed toward the window
    hull() {
        translate([-W/2+wall, wall, floor_t-eps]) cube([W-2*wall, eps, slope_rise]);
        translate([-W/2+wall, win_y, floor_t-eps]) cube([W-2*wall, eps, eps]);
    }
}

function pm_hole_pts() = [for (sx=[-1,1], sy=[-1,1]) [sx*pm_holes/2, pm_center_y + sy*pm_holes/2]];

/* ================= Body ================= */
module body() {
    difference() {
        union() {
            // floor
            translate([-W/2, 0, 0]) cube([W, D, floor_t]);
            // side walls
            for (s=[-1,1]) translate([s>0 ? W/2-wall : -W/2, 0, 0]) cube([wall, D, side_h]);
            // gabled back wall
            translate([0, wall, 0]) rotate([90,0,0]) linear_extrude(wall) gable_profile();
            // sloped hopper floor
            hopper_slope();
            // tray front lip
            translate([-W/2, D-lip_t, 0]) cube([W, lip_t, lip_h]);
            // perch peg bosses on lip
            for (s=[-1,1]) translate([s*perch_peg_x, D-lip_t/2, 0])
                cylinder(d=perch_peg_d+4, h=lip_h);
        }
        // window grooves in side walls (closed at bottom: window rests at win_z0)
        for (s=[-1,1])
            translate([s > 0 ? W/2 - wall - eps : -W/2 + wall - groove_d, win_y - 0.25, win_z0])
                cube([groove_d + eps, groove_w, side_h]);
        // roof release button holes
        for (s=[-1,1]) translate([s*W/2, snap_y, snap_z]) rotate([0,90,0])
            cylinder(d=btn_d+0.8, h=10, center=true);
        // perch peg holes
        for (s=[-1,1]) translate([s*perch_peg_x, D-lip_t/2, lip_h-10])
            cylinder(d=perch_peg_d+clr, h=11);
        // tray drain holes: 1 mm, smaller than any seed (nyjer is ~1.3 mm wide) so only water gets out
        for (x=[-60:8:60], y=[win_y+win_t+6 : 6 : D-lip_t-3])
            translate([x, y, -1]) cylinder(d=drain_d, h=floor_t+2, $fn=12);
        // round cable hole in the closed back wall, lined up with the window's cable tube
        if (cable_passthrough)
            translate([0, wall + 1, cam_z]) rotate([90,0,0]) cylinder(d=cable_id, h=wall + 2);
        // heat-set insert holes for pole mount
        for (p = pm_hole_pts()) translate([p[0], p[1], -eps]) cylinder(d=insert_d, h=insert_depth);
    }
}

/* ================= Roof ================= */
module roof_slab_profile() {
    x1 = W/2 + eave;
    polygon([[0, roof_bottom(0)], [x1, roof_bottom(x1)],
             [x1, roof_bottom(x1) + roof_t/cos(pitch)], [0, roof_bottom(0) + roof_t/cos(pitch)]]);
}

module snap_arm(s) {
    // flexible cantilever hanging inside the side wall, with outward release button
    xin = W/2 - wall - clr;              // inner wall face minus clearance
    translate([s > 0 ? xin - arm_t : -xin, snap_y - arm_w/2, arm_z0])
        cube([arm_t, arm_w, roof_bottom(xin - arm_t) - arm_z0 + 1]);
    // button peg, chamfered underneath so it rides over the wall top on install
    translate([s*(xin - 0.6), snap_y, snap_z]) rotate([0, s*90, 0])
        difference() {
            cylinder(d=btn_d, h=wall + clr + 1.2);
            lead_in(s);   // 45 deg lead-in on the lower side
        }
}

module lead_in(s) {
    // removes lower outer corner of the peg; in local coords +Z = outward, rotated about Y
    // local X maps to world -Z for s>0 and +Z for s<0
    lx = s > 0 ? 1 : -1;
    translate([lx * btn_d/2, 0, wall + clr + 1.2]) rotate([0, lx * 45, 0])
        cube([btn_d*0.9, btn_d*2, btn_d*0.9], center=true);
}

module eyelet() {
    // Hanging eyelet astride the ridge. Its base is a saddle whose underside follows
    // both roof planes, so the sides meet the roof instead of floating over the slope.
    w   = eyelet_w/2;
    len = eyelet_len;
    drop = w*k;                        // how far the roof top falls over the half width
    translate([0, eyelet_y, roof_bottom(0) + roof_t/cos(pitch)])
        difference() {
            union() {
                hull() {
                    translate([-w, 0, -eps]) cube([2*w, len, eps]);
                    translate([0, 0, eyelet_h]) rotate([-90,0,0]) cylinder(r=w, h=len);
                }
                // saddle skirt: inverted-V underside, sunk 1 mm into the roof for a solid weld
                translate([0, len, 0]) rotate([90,0,0]) linear_extrude(len)
                    polygon([[-w, -drop - 1], [0, -1], [w, -drop - 1], [w, 1], [-w, 1]]);
            }
            translate([0, -1, eyelet_h]) rotate([-90,0,0]) cylinder(d=eyelet_bore, h=len + 2);
        }
}

module roof() {
    difference() {
        union() {
            for (m=[0,1]) mirror([m,0,0])
                translate([0, roof_y1, 0]) rotate([90,0,0]) linear_extrude(roof_y1 - roof_y0) roof_slab_profile();
            for (s=[-1,1]) snap_arm(s);
            // front gable trim lip (stiffens the open front edge)
            for (m=[0,1]) mirror([m,0,0])
                hull() {
                    translate([0, roof_y1 - 4, roof_bottom(0) - 4]) cube([eps, 4, 4]);
                    translate([W/2 - 6, roof_y1 - 4, roof_bottom(W/2 - 6) - 4]) cube([eps, 4, 4]);
                }
            if (hang_eyelet) eyelet();
        }
        // keep the lip from clipping the window top / side walls (only needed if it sits over the body)
        if (roof_y1 - 5 < D)
            translate([-W/2 + wall, roof_y1 - 5, side_h - 50]) cube([W - 2*wall, 6, 50 + eps]);
    }
}

/* ================= Window + camera dock ================= */
win_w = W - 2*wall + 2*groove_d - 0.6;   // width that fits grooves
win_h = side_h - win_z0;
win_roof_gap = 1.0;   // clearance between the window's gable top and the roof underside

// Window outline in XZ: rectangle up to the side-wall top, then a gable that
// follows the roof underside so the front is closed all the way to the ridge.
module window_profile() {
    polygon([[-win_w/2, win_z0],
             [ win_w/2, win_z0],
             [ win_w/2, roof_bottom(win_w/2) - win_roof_gap],
             [ 0,       roof_bottom(0)       - win_roof_gap],
             [-win_w/2, roof_bottom(win_w/2) - win_roof_gap]]);
}

module window() {
    yf = win_y + win_t;              // window front face
    difference() {
        union() {
            // window plate (rectangle + gable up to the roof)
            translate([0, win_y, 0]) rotate([90,0,0]) mirror([0,0,1]) linear_extrude(win_t) window_profile();
            // dock cup projecting back into the hopper
            translate([0, yf, cam_z]) rotate([90,0,0]) cylinder(d=cup_id + 2*cup_wall, h=cup_depth + 2);
            if (cable_passthrough)
                // tube stops just short of the back wall's inner face so the window still slides down
                translate([0, yf - cup_depth, cam_z]) rotate([90,0,0]) cylinder(d=cable_od, h=yf - cup_depth - wall - clr);
        }
        // cup bore
        translate([0, yf + 1, cam_z]) rotate([90,0,0]) cylinder(d=cup_id, h=cup_depth + 1);
        // bayonet slots (relative to front face)
        translate([0, yf, cam_z]) mirror([0,1,0]) bayonet_cut_y();
        if (cable_passthrough)
            translate([0, yf - cup_depth + 1, cam_z]) rotate([90,0,0]) cylinder(d=cable_id, h=200);
    }
}

function lug_width(i) = i == 0 ? lug_w_key : lug_w;

// bayonet cut oriented along -Y from origin (front face)
module bayonet_cut_y() {
    // build in +Z then rotate so axis -> +Y (mirror above flips to -Y)
    rotate([-90,0,0]) {
        for (i=[0:2]) rotate([0,0,i*120]) {
            ang = lug_width(i) * 1.2 / (cup_id/2) * 180 / PI;
            // axial entry
            translate([0,0,-1]) rotate([0,0,90 - ang/2]) rotate_extrude(angle=ang)
                translate([cup_id/2 - 1, 0]) square([lug_h + 1 + clr, lug_pos + lug_t + 2.5]);
            // circumferential lock
            translate([0,0,lug_pos - 0.4]) rotate([0,0,90 - ang/2 - lug_turn]) rotate_extrude(angle=ang + lug_turn)
                translate([cup_id/2 - 1, 0]) square([lug_h + 1 + clr, lug_t + 0.8]);
        }
    }
}

/* ================= Camera pod ================= */
// Pod coordinates: axis along +Z, front ring face at z = pod_ring_t, barrel to -Z.
// Local +Y is world DOWN once docked (see pod_in_place). Modelled in the locked position.
module pod() {
    difference() {
        union() {
            difference() {
                union() {
                    translate([0,0,-pod_len]) cylinder(d=pod_od, h=pod_len);
                    cylinder(d=pod_ring_od, h=pod_ring_t);              // front ring (sits proud of dock)
                    // bayonet lugs, shown locked (twisted lug_turn from the entry slots)
                    for (i=[0:2]) rotate([0,0,i*120 - lug_turn]) {
                        ang = lug_width(i) / (pod_od/2) * 180 / PI;
                        translate([0,0,-(lug_pos + lug_t)]) rotate([0,0,90 - ang/2])
                            rotate_extrude(angle=ang) translate([pod_od/2 - 0.5, 0]) square([lug_h + 0.5, lug_t]);
                    }
                }
                // cavity
                translate([0,0,-pod_len + pod_wall]) cylinder(d=pod_id, h=pod_len + pod_ring_t);
            }
            // sled rails (run the full barrel so the sled slides in from the front)
            intersection() {
                translate([0,0,-pod_len]) cylinder(d=pod_id + 1, h=pod_len);
                for (s=[-1,1]) translate([s > 0 ? rail_x : -pod_od/2, sled_y - sled_t - 1.2, -pod_len])
                    cube([pod_od/2 - rail_x, sled_t + 2.4 + 0.4, pod_len]);
            }
        }
        // sled slots
        for (s=[-1,1]) translate([s > 0 ? rail_x : -pod_od/2, sled_y - sled_t - 0.2, -pod_len + pod_wall])
            intersection() {
                cube([pod_od/2 - rail_x, sled_t + 0.4, pod_len]);
                translate([s > 0 ? -rail_x : pod_od/2, 0, 0]) cylinder(r=pod_id/2 + 0.8, h=pod_len);
            }
        // faceplate recess, with an alignment notch at the top (-Y)
        translate([0,0,pod_ring_t - face_t]) {
            cylinder(d=pod_ring_od - 6 + clr, h=face_t + 1);
            translate([-2.4, -(pod_ring_od - 6)/2 - 1.8, 0]) cube([4.8, 3, face_t + 1]);
        }
        // faceplate screw holes (M2 self-tapping)
        for (a=[30:120:270]) rotate([0,0,a]) translate([face_screw_rr, 0, -6]) cylinder(d=1.7, h=20, $fn=16);
        // cable hole in pod back (power leads from the Pi's 5V/GND pins)
        if (cable_passthrough) translate([0,0,-pod_len - 1]) cylinder(d=cable_id, h=pod_wall + 2);
        // twist grip notches
        for (a=[0:30:330]) rotate([0,0,a + 15]) translate([pod_ring_od/2 + 0.6, 0, -1]) cylinder(d=3, h=pod_ring_t + 2, $fn=16);
    }
}

// Sled for the Pi Zero 2 W, modelled flat (print orientation): plate on z=0,
// standoffs up, CSI-connector end of the Pi at y=0 over the front of the sled.
module sled() {
    off = pi_front_z - sled_front_z;   // Pi overhang past the sled front (negative = behind)
    difference() {
        union() {
            translate([-sled_w/2, 0, 0]) cube([sled_w, sled_len, sled_t]);
            for (h = pi_holes) translate([h[0] - pi_x, h[1] - off, 0]) cylinder(d=5, h=sled_t + sled_standoff, $fn=24);
            // pull tab at the front, below the camera ribbon loop
            translate([-6, -0.01, 0]) cube([12, 2, sled_t + 2.5]);
        }
        for (h = pi_holes) translate([h[0] - pi_x, h[1] - off, -1]) cylinder(d=2.2, h=sled_t + sled_standoff + 2, $fn=16);   // M2.5 self-tap
        translate([0, 6, -1]) cylinder(d=6, h=sled_t + 2);   // finger hole to pull the sled out
        // lighten / airflow
        for (y=[16:12:sled_len - 14]) translate([-6, y, -1]) cube([12, 7, sled_t + 2]);
    }
}

// camera frame: origin at lens front centre, +Z = optical axis, +Y = image up.
// Children are placed in faceplate coordinates (z=0 inner face, z=face_t outer face).
module cam_frame() {
    translate([0, 0, face_t - lens_setback]) rotate([0,0,180]) rotate([cam_tilt,0,0]) children();
}

module cam_aperture() {
    a0 = cam_barrel_d/2 + 0.4;
    L  = 12;
    hull() {
        translate([-a0, -a0, -0.01]) cube([2*a0, 2*a0, 0.01]);
        translate([-(a0 + L*tan(cam_hfov/2 + cam_fov_margin)), -(a0 + L*tan(cam_vfov/2 + cam_fov_margin)), L])
            cube([2*(a0 + L*tan(cam_hfov/2 + cam_fov_margin)), 2*(a0 + L*tan(cam_vfov/2 + cam_fov_margin)), 0.01]);
    }
}

module faceplate() {
    fd = pod_ring_od - 6;
    difference() {
        union() {
            cylinder(d=fd, h=face_t);
            translate([-2, -fd/2 - 1.2, 0]) cube([4, 2.5, face_t]);   // alignment key (top)
            // Camera Module 3 standoffs, tilted with the camera
            intersection() {
                cam_frame() for (p = cam_holes) translate([p[0], p[1], -cam_lens_h]) cylinder(d=cam_standoff_d, h=cam_lens_h + 2, $fn=24);
                translate([0,0,-30]) cylinder(d=fd, h=30 + face_t - 0.3);
            }
        }
        cam_frame() {
            cam_aperture();
            translate([0,0,-cam_barrel_h - 0.5]) cylinder(d=cam_barrel_d + 1.2, h=cam_barrel_h + 1, $fn=48);
            translate([-cam_housing/2, -cam_housing/2, -cam_lens_h - 0.01]) cube([cam_housing, cam_housing, cam_lens_h - cam_barrel_h + 0.3]);
            // PCB + back-side parts must never touch the standoff faces except at the holes
            translate([-cam_pcb[0]/2 - 0.5, -(cam_pcb[1] - cam_top) - 0.5, -cam_lens_h - cam_pcb[2] - cam_back - 5])
                cube([cam_pcb[0] + 1, cam_pcb[1] + 1, cam_pcb[2] + cam_back + 5]);
            for (p = cam_holes) translate([p[0], p[1], -cam_lens_h - 1]) cylinder(d=1.7, h=6, $fn=16);   // M2 pilot
        }
        // screw holes to pod ring (countersunk)
        for (a=[30:120:270]) rotate([0,0,a]) translate([face_screw_rr, 0, -1]) {
            cylinder(d=2.3, h=face_t + 2, $fn=16);
            translate([0,0,1 + face_t - 1.2]) cylinder(d1=2.3, d2=4.3, h=1.2 + eps, $fn=16);
        }
        // decorative indicator slits (like the original's LED/mic marks)
        for (s=[-1,1]) translate([s*17, 0, face_t - 0.6]) hull() {
            translate([-2.5,0,0]) cylinder(d=1.6, h=1, $fn=12);
            translate([2.5,0,0]) cylinder(d=1.6, h=1, $fn=12);
        }
    }
}

/* ---------- reference geometry (not printed) ---------- */
module camera_module3() {   // camera frame, from the official STEP model
    yb = -(cam_pcb[1] - cam_top);   // bottom (connector) edge
    translate([-cam_pcb[0]/2, yb, -cam_lens_h - cam_pcb[2]]) cube(cam_pcb);
    translate([-5.45, -5.45, -cam_lens_h]) cube([10.9, 10.9, cam_sq_h - 0.03]);        // AF / holder block
    translate([0,0,-cam_barrel_h - 0.1]) cylinder(d=cam_barrel_d, h=cam_barrel_h + 0.1);  // lens body
    translate([-5.4, -5.4, -cam_lens_h]) cube([11.15, 18.1, 2.06]);                    // front-side flex/stiffener
    translate([-11.46, yb + 0.37, -cam_lens_h - cam_pcb[2] - cam_back]) cube([22.92, 6.54, cam_back]);   // FPC connector
}

module usb_plug_env() {   // pod coords: adapter at the PWR port + USB-C plug running back to the pod back
    x0 = pi_x + pi_size[0]/2 + 0.5;
    yc = pi_y_bot - pi_size[2] - 1.3;   // port centre height
    translate([x0, yc - usb_env[1]/2, -pod_len + pod_wall + 2]) cube([usb_env[0], usb_env[1], usb_port_z + usb_env[2]/2 + pod_len - pod_wall - 2]);
}

module pi_zero2w() {   // pod coords
  translate([pi_x, 0, 0]) {
    translate([-pi_size[0]/2, pi_y_bot - pi_size[2], pi_front_z - pi_size[1]]) cube([pi_size[0], pi_size[2], pi_size[1]]);
    // top-side parts (SiP, CSI, ports), worst-case envelope
    translate([-pi_size[0]/2 + 1, pi_y_bot - pi_size[2] - pi_top_h, pi_front_z - pi_size[1] + 1]) cube([pi_size[0] - 1, pi_top_h, pi_size[1] - 2]);
    translate([pi_size[0]/2 - 4, pi_y_bot - pi_size[2] - pi_top_h, pi_front_z - pi_size[1] + 6]) cube([5, pi_top_h, 52]);   // port overhang
    translate([-6, pi_y_bot - pi_size[2] - 1.4, pi_front_z - pi_size[1] - pi_sd]) cube([11, 1.4, pi_sd + 1]);   // microSD
  }
}

/* ================= Perch ================= */
module perch() {
    // modelled in place; pegs drop into the lip holes
    ybar = D + perch_reach;
    zbar = lip_h + 6;
    for (s=[-1,1]) {
        translate([s*perch_peg_x, D - lip_t/2, lip_h - 9.5]) cylinder(d=perch_peg_d, h=9.5 + 2);
        hull() {
            translate([s*perch_peg_x, D - lip_t/2, lip_h + 1]) sphere(d=perch_bar_d);
            translate([s*perch_peg_x, ybar, zbar]) sphere(d=perch_bar_d);
        }
    }
    hull() for (s=[-1,1]) translate([s*perch_peg_x, ybar, zbar]) sphere(d=perch_bar_d);
}

/* ================= Pole mount ================= */
module polemount() {
    // modelled in place under the body (top face at z=0)
    difference() {
        union() {
            translate([-pm_size/2, pm_center_y - pm_size/2, -pm_t]) cube([pm_size, pm_size, pm_t]);
            translate([0, pm_center_y, -pm_t - pm_sock_h]) cylinder(d=pole_d + 8, h=pm_sock_h);
            // gussets
            for (a=[0:90:270]) translate([0, pm_center_y, 0]) rotate([0,0,a + 45])
                hull() {
                    translate([pole_d/2 + 2, -1.5, -pm_t - pm_sock_h + 8]) cube([eps, 3, eps]);
                    translate([pole_d/2 + 2, -1.5, -pm_t]) cube([22, 3, eps]);
                }
        }
        translate([0, pm_center_y, -pm_t - pm_sock_h - 1]) cylinder(d=pole_d, h=pm_sock_h - 2);
        // set screw
        translate([0, pm_center_y, -pm_t - pm_sock_h + 10]) rotate([0,90,0]) cylinder(d=3.4, h=40);
        for (p = pm_hole_pts()) translate([p[0], p[1], -pm_t - 1]) {
            cylinder(d=screw_d, h=pm_t + 2);
            cylinder(d=8, h=1 + pm_t - 3);     // counterbore from below
        }
    }
}

/* ================= Placement ================= */
module sled_in_pod() {
    // sled print frame -> pod frame (plate underside at +sled_y, standoffs toward -Y)
    multmatrix([[-1,0,0,0],[0,0,-1,sled_y],[0,-1,0,sled_front_z],[0,0,0,1]]) sled();
}

module pod_in_place(ex=0, parts=true, electronics=false) {
    translate([0, win_y + win_t + ex, cam_z]) rotate([-90,0,0]) {
        if (parts) {
            pod();
            translate([0,0,pod_ring_t - face_t + 0.01 + ex*0.5]) faceplate();
            translate([0,0,ex*0.25]) sled_in_pod();
        }
        if (electronics) {
            translate([0,0,pod_ring_t - face_t + ex*0.5]) cam_frame() camera_module3();
            translate([0,0,ex*0.25]) { pi_zero2w(); usb_plug_env(); }
        }
    }
}

module assembly(ex=0) {
    color("#b9cdbd") body();
    color("#a9c2ae") translate([0,0,ex*1.4]) roof();
    color("#cfe8ff", 0.45) translate([0, ex*0.4, ex*0.5]) window();
    color("#eeeae0") pod_in_place(ex*1.2);
    if (show_electronics) color("#2e8b57", 0.8) pod_in_place(ex*1.2, parts=false, electronics=true);
    color("white") translate([0, ex*0.6, ex*0.2]) perch();
    color("#dddddd") translate([0, 0, -ex*0.4]) polemount();
}

/* ================= Print orientations ================= */
if (part == "body")        body();
if (part == "roof")        rotate([90,0,0]) translate([0, -roof_y0, 0]) roof();          // back edge on bed
if (part == "window")      translate([0, 0, win_y + win_t]) rotate([-90,0,0]) translate([0,0,-cam_z]) window();   // front face on bed
if (part == "pod")         rotate([180,0,0]) translate([0,0,-pod_ring_t]) pod();          // front ring on bed
if (part == "sled")        sled();                                                        // plate on bed, standoffs up
if (part == "faceplate")   translate([0,0,face_t]) rotate([180,0,0]) faceplate();       // outside face on bed
if (part == "perch")       translate([0,0,perch_bar_d/2]) rotate([-135,0,0]) translate([0, -(D + perch_reach), -(lip_h + 6)]) perch();   // bar on bed, arms + pegs rise steeply (no supports)
if (part == "polemount")   rotate([180,0,0]) translate([0, -pm_center_y, 0]) polemount();   // flange on bed
if (part == "assembly")    assembly(0);
if (part == "podcheck")    pod_in_place();                       // pod + faceplate + sled, docked
if (part == "electronics") pod_in_place(parts=false, electronics=true);

echo(str("Camera Module 3 ", cam_variant, ": f=", cam_focal, " mm, FOV ", cam_hfov, "x", cam_vfov,
         " deg, tilt ", round(cam_tilt*10)/10, " deg down, perched bird at ", round(cam_subject_dist), " mm (min focus ", cam_min_focus, " mm)",
         ", view at bird: ", round(2*cam_subject_dist*tan(cam_hfov/2)), " x ", round(2*cam_subject_dist*tan(cam_vfov/2)), " mm"));
if (cam_subject_dist < cam_min_focus)
    echo(str("WARNING: perched bird (", round(cam_subject_dist), " mm) is closer than the ", cam_variant,
             " lens can focus (", cam_min_focus, " mm). Use the Wide variant or increase perch_reach."));
if (part == "exploded")    assembly(40);
