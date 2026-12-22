"""
Where Power Flows — Blender scene builder
=========================================
Builds a 3D, animated version of the two-wire household circuit from the
"Where Power Flows" web app: copper conductors, a source, a resistive load,
the magnetic field (rings around each wire), the electric field (arcs from
hot to neutral), and the energy flow S = E x B / mu0 (glowing particles that
travel through the space AROUND the wires into the load).

Works in Blender 4.2+ (tested on Blender 5.3).

How to use
----------
A) Inside Blender:  Scripting tab -> Open this file -> Run Script.
   Press Space to play the animation, or Render > Render Animation.

B) From a terminal (no window), e.g. render an AC clip to PNG frames:
   blender -b -P power_flow_blender.py -- --mode AC --render --out /tmp/pf/frame_
   then join the frames:  ffmpeg -framerate 24 -i /tmp/pf/frame_%04d.png -pix_fmt yuv420p power_flow.mp4

Command-line options (all optional, after the "--"):
   --mode AC|DC|PULSE   supply type (default AC)
   --volts 120          RMS volts for AC, volts for DC / pulse height
   --amps 12.5          load current in amps
   --phi 0              load phase angle in degrees (AC only; 0 = heater)
   --pf 0.57 --lag      or give a power factor instead, with --lag (inductive) or --lead (capacitive)
   --example "washing machine"   appliance name shown in the on-screen title
   --seconds 4          clip length
   --res 1280x720       render size
   --samples 24         Cycles samples per pixel
   --render             render the animation after building
   --out //render/frame_   output path prefix for frames
   --blend file.blend   also save the built scene to this .blend file

Not to scale: time is slowed (AC shown at 0.5 Hz, a pulse ~10 million times
slower), and field brightness is normalized so the pattern stays visible.
"""
import bpy, bmesh, math, random, sys
from mathutils import Vector

# ---------------------------------------------------------------- settings
CFG = dict(mode="AC", volts=120.0, amps=12.5, phi=0.0, seconds=4.0, fps=24,
           res=(1280, 720), samples=24, render=False, out="//render/frame_", blend="")

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(argv):
        a = argv[i]
        nxt = argv[i + 1] if i + 1 < len(argv) else None
        if a == "--mode": CFG["mode"] = nxt.upper(); i += 1
        elif a == "--volts": CFG["volts"] = float(nxt); i += 1
        elif a == "--amps": CFG["amps"] = float(nxt); i += 1
        elif a == "--phi": CFG["phi"] = float(nxt); i += 1
        elif a == "--pf": CFG["pf"] = float(nxt); i += 1
        elif a == "--lag": CFG["pfsign"] = 1
        elif a == "--lead": CFG["pfsign"] = -1
        elif a == "--example": CFG["example"] = nxt; i += 1
        elif a == "--seconds": CFG["seconds"] = float(nxt); i += 1
        elif a == "--res": w, h = nxt.lower().split("x"); CFG["res"] = (int(w), int(h)); i += 1
        elif a == "--samples": CFG["samples"] = int(nxt); i += 1
        elif a == "--out": CFG["out"] = nxt; i += 1
        elif a == "--blend": CFG["blend"] = nxt; i += 1
        elif a == "--render": CFG["render"] = True
        i += 1

parse_args()
if CFG.get("pf") is not None:       # power factor given: convert to phase angle (+ lagging, - leading)
    CFG["phi"] = CFG.get("pfsign", 1) * math.degrees(math.acos(max(0.0, min(1.0, CFG["pf"]))))
MODE = CFG["mode"]
AC_PERIOD = 2.0                  # seconds of animation per AC cycle (60 Hz slowed 120x)
PULSE_PERIOD, PULSE_TRANSIT, PULSE_WIDTH = 3.2, 1.6, 0.7
L0, L1 = -5.0, 5.0               # line runs along X from source to load
ZH, ZN = 1.0, -1.0               # hot wire on top, neutral below
SLICES = 7
random.seed(7)

# ---------------------------------------------------------------- physics (visual)
def local(u, t):
    """Normalized voltage and current at fraction u along the line, time t."""
    if MODE == "DC":
        return 1.0, 1.0
    if MODE == "AC":
        th = 2 * math.pi * t / AC_PERIOD
        return math.sin(th), math.sin(th - math.radians(CFG["phi"]))
    tau = (t % PULSE_PERIOD) - u * PULSE_TRANSIT
    on = 1.0 if 0 <= tau < PULSE_WIDTH else 0.0
    return on, on

GAIN_E = 0.45 + 0.55 * min(1.0, CFG["volts"] / 240.0)
GAIN_B = 0.45 + 0.55 * min(1.0, CFG["amps"] / 30.0)

def smooth(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)

# ---------------------------------------------------------------- scene reset
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights,
             bpy.data.cameras):
    for d in list(coll):
        coll.remove(d)

sc = bpy.context.scene
FPS = CFG["fps"]
NF = int(round(CFG["seconds"] * FPS))
sc.render.fps = FPS
sc.frame_start, sc.frame_end = 1, NF
try:
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'CONSTANT'
except Exception:
    pass

def link(ob):
    sc.collection.objects.link(ob)
    return ob

# ---------------------------------------------------------------- materials
def node_mat(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    m.node_tree.nodes.clear()
    return m, m.node_tree

def emission_mat(name, color, strength):
    m, nt = node_mat(name)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    em.inputs['Strength'].default_value = strength
    nt.links.new(em.outputs[0], out.inputs['Surface'])
    return m, em.inputs['Strength']

def principled(name, color, metallic=0.0, rough=0.5, emit=None):
    m, nt = node_mat(name)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Metallic'].default_value = metallic
    b.inputs['Roughness'].default_value = rough
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = 0.0
    nt.links.new(b.outputs[0], out.inputs['Surface'])
    return m, b

def key(socket, value, frame):
    socket.default_value = value
    socket.keyframe_insert('default_value', frame=frame)

COL_E = (0.20, 0.45, 1.00)
COL_B = (1.00, 0.18, 0.62)
COL_S = (1.00, 0.50, 0.04)
copper, _ = principled("Copper", (0.95, 0.52, 0.30), metallic=1.0, rough=0.25)
floor_m, _ = principled("Floor", (0.020, 0.024, 0.030), rough=0.32)
box_m, _ = principled("SourceBox", (0.32, 0.34, 0.37), metallic=0.3, rough=0.35)
res_m, res_b = principled("Resistor", (0.75, 0.66, 0.50), rough=0.6, emit=(1.0, 0.32, 0.06))
text_m, _ = emission_mat("Label", (0.92, 0.94, 0.97), 1.6)
part_m, part_str = emission_mat("Energy", COL_S, 6.0)

# ---------------------------------------------------------------- meshes
def mesh_from_bmesh(name, build):
    bm = bmesh.new()
    build(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me

def cylinder(name, radius, depth, loc, rot, mat, seg=32):
    me = mesh_from_bmesh(name, lambda bm: bmesh.ops.create_cone(
        bm, cap_ends=True, segments=seg, radius1=radius, radius2=radius, depth=depth))
    ob = link(bpy.data.objects.new(name, me))
    ob.location, ob.rotation_euler = loc, rot
    me.materials.append(mat)
    return ob

cone_me = mesh_from_bmesh("ArrowCone", lambda bm: bmesh.ops.create_cone(
    bm, cap_ends=True, segments=16, radius1=0.06, radius2=0.0, depth=0.16))
cone_me.materials.append(None)
sphere_me = mesh_from_bmesh("EnergyDot", lambda bm: bmesh.ops.create_icosphere(
    bm, subdivisions=2, radius=0.038))
sphere_me.materials.append(part_m)

# wires (hot and neutral) + short leads into the resistor
for z, nm in ((ZH, "Hot"), (ZN, "Neutral")):
    cylinder(f"Wire_{nm}", 0.1, L1 - L0 + 0.5, (0.05, 0, z), (0, math.pi / 2, 0), copper)
    cylinder(f"Lead_{nm}", 0.07, 0.4, (L1, 0, z * 0.8), (0, 0, 0), copper)

# load: a resistor that glows with delivered power
cylinder("ResistorBody", 0.2, 1.2, (L1, 0, 0), (0, 0, 0), res_m)
for k, zz in enumerate((0.35, 0.15, -0.05)):
    band_m, _ = principled(f"Band{k}", [(0.45, 0.2, 0.05), (0.05, 0.05, 0.05), (0.8, 0.1, 0.05)][k], rough=0.5)
    cylinder(f"Band{k}", 0.205, 0.08, (L1, 0, zz), (0, 0, 0), band_m)
load_light = bpy.data.lights.new("LoadGlow", 'POINT')
load_light.color = (1.0, 0.45, 0.15)
load_light.shadow_soft_size = 0.3
link(bpy.data.objects.new("LoadGlow", load_light)).location = (L1 + 0.35, -0.35, 0)

# source box
src = cylinder("Source", 1.0, 1.0, (L0 - 0.75, 0, 0), (0, 0, 0), box_m, seg=4)
src.scale = (0.75, 0.75, 1.55)
src.rotation_euler = (0, 0, math.pi / 4)

# floor
floor_me = mesh_from_bmesh("Floor", lambda bm: bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=200))
floor_me.materials.append(floor_m)
link(bpy.data.objects.new("Floor", floor_me)).location = (0, 0, -2.4)

# ---------------------------------------------------------------- field geometry
def tube(name, pts, mat, bevel=0.014, cyclic=False):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = bevel
    cu.bevel_resolution = 3
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = (*c, 1)
    sp.use_cyclic_u = cyclic
    cu.materials.append(mat)
    return link(bpy.data.objects.new(name, cu))

def ring_pts(X, zw, r, forward, n=64):
    pts = [Vector((X, r * math.cos(a), zw + r * math.sin(a)))
           for a in (2 * math.pi * k / n for k in range(n))]
    return pts if forward else pts[::-1]

def arc_pts(X, c, n=48):
    """E line through both conductors (circle in the Y-Z plane), hot -> neutral."""
    if c is None:
        return [Vector((X, 0, ZH - 2 * k / n)) for k in range(n + 1)]
    R = math.hypot(1, c)
    g0, g1 = math.atan2(1, -c), math.atan2(-1, -c)
    if c > 0:
        g1 += 2 * math.pi
    return [Vector((X, c + R * math.cos(g), R * math.sin(g)))
            for g in (g0 + (g1 - g0) * k / n for k in range(n + 1))]

class Path:
    def __init__(self, pts, cyclic):
        self.p = pts + ([pts[0]] if cyclic else [])
        self.cum = [0.0]
        for a, b in zip(self.p, self.p[1:]):
            self.cum.append(self.cum[-1] + (b - a).length)
    def at(self, s):
        d = (s % 1.0) * self.cum[-1]
        for k in range(1, len(self.cum)):
            if self.cum[k] >= d:
                a, b = self.p[k - 1], self.p[k]
                f = (d - self.cum[k - 1]) / max(1e-9, self.cum[k] - self.cum[k - 1])
                return a.lerp(b, f), (b - a).normalized()
        return self.p[-1], (self.p[-1] - self.p[-2]).normalized()

slices = []
for k in range(SLICES):
    u = 0.15 + 0.73 * k / (SLICES - 1)
    X = L0 + (L1 - L0) * u
    mE, sE = emission_mat(f"E_{k}", COL_E, 3.0)
    mB, sB = emission_mat(f"B_{k}", COL_B, 3.0)
    arrows = []
    # magnetic field: two rings around each conductor
    for zw, fwd in ((ZH, True), (ZN, False)):       # hot current +X, neutral current -X
        for r in (0.34, 0.62):
            pts = ring_pts(X, zw, r, fwd)
            tube(f"B_{k}_{zw}_{r}", pts, mB)
            for off in (0.0, 0.5):
                arrows.append(("B", Path(pts, True), off))
    # electric field: arcs from hot to neutral
    for c in (None, 0.35, -0.35, 1.1, -1.1):
        pts = arc_pts(X, c)
        tube(f"E_{k}_{c}", pts, mE)
        for off in (0.0, 0.5):
            arrows.append(("E", Path(pts, False), off))
    objs = []
    for kind, path, off in arrows:
        ob = link(bpy.data.objects.new(f"Arrow_{kind}_{k}", cone_me))
        ob.material_slots[0].link = 'OBJECT'
        ob.material_slots[0].material = mE if kind == "E" else mB
        ob.rotation_mode = 'QUATERNION'
        objs.append((kind, path, off, ob))
    slices.append(dict(u=u, sE=sE, sB=sB, arrows=objs, phE=0.0, phB=0.0))

# energy particles
parts = []
for n in range(170):
    out = n % 4 == 0
    if out:
        z = random.choice((-1, 1)) * random.uniform(1.25, 1.95)
        y = random.uniform(-0.9, 0.9)
    else:
        z = random.uniform(-0.8, 0.8)
        y = random.uniform(-0.6, 0.6)
    ob = link(bpy.data.objects.new(f"S_{n}", sphere_me))
    parts.append(dict(u=random.random(), y=y, z=z, out=out, ob=ob))

# ---------------------------------------------------------------- labels
def label(txt, loc, size=0.32):
    cu = bpy.data.curves.new(txt, 'FONT')
    cu.body = txt
    cu.size = size
    cu.align_x = 'CENTER'
    cu.materials.append(text_m)
    ob = link(bpy.data.objects.new("Label_" + txt, cu))
    ob.location = loc
    return ob

PHI = CFG["phi"]
EX = f" ({CFG['example']})" if CFG.get("example") else ""
PFV = math.cos(math.radians(PHI))
if MODE == "AC" and PHI > 0.05:
    TITLE = (f"Inductive load{EX}, PF {PFV:.2f} lagging: current lags voltage\n"
             "Energy flows back to the source for part of each cycle")
elif MODE == "AC" and PHI < -0.05:
    TITLE = (f"Capacitive load{EX}, PF {PFV:.2f} leading: current leads voltage\n"
             "Energy flows back to the source for part of each cycle")
elif MODE == "AC":
    TITLE = (f"Resistive load{EX}, PF 1.00: current and voltage in step\n"
             "Energy flows outside the copper, always toward the load")
else:
    TITLE = "Energy flows here, outside the copper"
volts_txt = f"{CFG['volts']:.0f} V " + {"AC": "AC", "DC": "DC", "PULSE": "pulse"}[MODE]
labels = [label("Hot", (L0 + 0.55, 0, ZH + 0.28)), label("Neutral", (L0 + 1.05, 0, ZN - 0.55)),
          label(volts_txt, (L0 - 0.9, 0, -2.25)), label("Load", (L1, 0, -1.6)),
          label(TITLE, (0, 0, 2.62), 0.24)]

# ---------------------------------------------------------------- camera & lights
target = link(bpy.data.objects.new("CamTarget", None))
target.location = (0.4, 0, -0.15)
cam = link(bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera")))
cam.data.lens = 30
sc.camera = cam
tc = cam.constraints.new('TRACK_TO')
tc.target, tc.track_axis, tc.up_axis = target, 'TRACK_NEGATIVE_Z', 'UP_Y'
for ob in labels:
    c = ob.constraints.new('TRACK_TO')
    c.target, c.track_axis, c.up_axis = cam, 'TRACK_Z', 'UP_Y'
cam.location = (5.8, -10.4, 4.2)
cam.keyframe_insert('location', frame=1)
cam.location = (8.6, -9.0, 4.6)
cam.keyframe_insert('location', frame=NF)
try:
    for fc in cam.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'BEZIER'
except Exception:
    pass  # Blender 5 layered actions: camera simply moves in steps-free constant; harmless

for name, loc, energy, size, col in (("Key", (2, -6, 8), 700, 6, (1.0, 0.97, 0.92)),
                                     ("Rim", (-6, 6, 4), 350, 4, (0.6, 0.75, 1.0))):
    li = bpy.data.lights.new(name, 'AREA')
    li.energy, li.size, li.color = energy, size, col
    ob = link(bpy.data.objects.new(name, li))
    ob.location = loc
    c = ob.constraints.new('TRACK_TO')
    c.target, c.track_axis, c.up_axis = target, 'TRACK_NEGATIVE_Z', 'UP_Y'

world = sc.world or bpy.data.worlds.new("World")
sc.world = world
try:
    world.use_nodes = True
except Exception:
    pass
bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
if bg:
    bg.inputs['Color'].default_value = (0.010, 0.013, 0.018, 1)
    bg.inputs['Strength'].default_value = 1.0

# ---------------------------------------------------------------- animate
dt = 1.0 / FPS
SCALE0 = Vector((0, 0, 0))
for f in range(1, NF + 1):
    t = (f - 1) * dt
    # fields per slice
    for s in slices:
        v, i = local(s["u"], t)
        aE, aB = v * GAIN_E, i * GAIN_B
        key(s["sE"], 0.12 + 3.2 * abs(aE), f)
        key(s["sB"], 0.12 + 3.2 * abs(aB), f)
        s["phE"] += aE * 0.45 * dt
        s["phB"] += aB * 0.35 * dt
        for kind, path, off, ob in s["arrows"]:
            a = aE if kind == "E" else aB
            ph = s["phE"] if kind == "E" else s["phB"]
            pos, tan = path.at(off + ph)
            if a < 0:
                tan = -tan
            ob.location = pos
            ob.rotation_quaternion = tan.to_track_quat('Z', 'Y')
            ob.scale = Vector((1, 1, 1)) * min(1.0, abs(a) * 1.6)
            ob.keyframe_insert('location', frame=f)
            ob.keyframe_insert('rotation_quaternion', frame=f)
            ob.keyframe_insert('scale', frame=f)
    # energy particles: S = E x B points from source to load
    v, i = local(0.5, t)
    pnorm = v * i
    key(part_str, 1.2 + 3.5 * abs(pnorm) * GAIN_E * GAIN_B, f)
    for p in parts:
        vv, ii = local(p["u"], t)
        pl = vv * ii
        if MODE == "PULSE":
            p["u"] += dt / PULSE_TRANSIT
            vis = 1.0 if pl > 0 else 0.0
        else:
            p["u"] += dt * 0.28 * pl
            vis = min(1.0, abs(pl) * 2.0)
        if p["u"] > 1: p["u"] -= 1
        if p["u"] < 0: p["u"] += 1
        u = p["u"]
        conv = max(smooth(0.84, 1.0, u), smooth(0.16, 0.0, u))
        y, z = p["y"], p["z"]
        if p["out"]:
            vis *= min(1.0, (1 - u) / 0.12, u / 0.08)
        else:
            y, z = y * (1 - 0.8 * conv), z * (1 - 0.75 * conv)
        p["ob"].location = (L0 + (L1 - L0) * u, y, z)
        p["ob"].scale = Vector((3.4, 1, 1)) * vis
        p["ob"].keyframe_insert('location', frame=f)
        p["ob"].keyframe_insert('scale', frame=f)
    # load heating
    vl, il = local(1.0, t)
    pl = il * il * max(0.0, math.cos(math.radians(CFG["phi"])))  # resistive heating ~ i^2 R
    key(res_b.inputs['Emission Strength'], 7.0 * pl, f)
    load_light.energy = 120.0 * pl
    load_light.keyframe_insert('energy', frame=f)

# ---------------------------------------------------------------- render setup
sc.render.engine = 'CYCLES'
sc.cycles.samples = CFG["samples"]
sc.cycles.use_denoising = True
sc.cycles.max_bounces = 4
try:
    sc.cycles.device = 'CPU'
    sc.render.use_persistent_data = True
except Exception:
    pass
sc.render.resolution_x, sc.render.resolution_y = CFG["res"]
sc.render.resolution_percentage = 100
sc.render.image_settings.file_format = 'PNG'
sc.render.filepath = CFG["out"]
try:
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
except Exception:
    pass
sc.frame_set(1)

if CFG["blend"]:
    bpy.ops.wm.save_as_mainfile(filepath=CFG["blend"])
if CFG["render"]:
    bpy.ops.render.render(animation=True)
print(f"Built Where-Power-Flows scene: mode={MODE}, frames={NF}")
