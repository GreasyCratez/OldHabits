"""stomp3d bake (runs inside Blender): blender -b -P s3_bake.py -- <job dir> [--draft] [--check]

Reads <job>/scene.json + print.png (+ foil.png, relief.png) written by stomp3d.Scene.export(), builds every slab with
its hardware in ONE scene on the butcher-block desk and writes to <job>/out/:
  base.png            the page background: no toggle bats, LEDs dark, keys unlit
  bat0..2.png         the same view with every toggle in its 1st / 2nd / 3rd position
  lit1..n.png         the same view with every LED in its n-th colour and every key lit
  anchors.json        where everything landed on the screen, plus what the hardware hides (ray-cast)
--check only projects and ray-casts (no render, about 3 s). World unit = inch, 128 flat page pixels = 1 inch.
MIT, (c) 2026 GreasyCratez.
"""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]
JOB = Path(ARGS[0])
DRAFT, CHECK = "--draft" in ARGS, "--check" in ARGS
SC = json.loads((JOB / "scene.json").read_text(encoding="utf-8"))
DESKDIR = Path(next(a.split("=", 1)[1] for a in ARGS if a.startswith("--desk=")))
OUT = JOB / "out"
OUT.mkdir(exist_ok=True)
W, HT = 1280, 628
U = 1 / 128.0
CAM = SC["camera"]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 28 if DRAFT else int(SC.get("samples", 128))
scene.cycles.use_denoising = True
prefs = bpy.context.preferences.addons["cycles"].preferences
for backend in ("OPTIX", "CUDA", "HIP", "METAL"):
    try:
        prefs.compute_device_type = backend
        prefs.refresh_devices()
        if any(dev.type == backend for dev in prefs.devices):
            for dev in prefs.devices:
                dev.use = dev.type == backend
            scene.cycles.device = "GPU"
            break
    except (TypeError, RuntimeError):
        continue
scene.render.resolution_x, scene.render.resolution_y = W, HT
scene.render.resolution_percentage = 100
scene.render.image_settings.color_mode = "RGB"
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
scene.world = bpy.data.worlds.new("Studio")
scene.world.use_nodes = True
bgn = scene.world.node_tree.nodes["Background"]
bgn.inputs[0].default_value = (0.42, 0.42, 0.44, 1)
bgn.inputs[1].default_value = 0.35


def srgb(c):
    return tuple((v / 255.0) / 12.92 if v / 255.0 <= 0.04045 else ((v / 255.0 + 0.055) / 1.055) ** 2.4 for v in c[:3])


def material(name, color, metal=0.0, rough=0.4, coat=0.0, spec=0.5, linear=False, coat_rough=0.07):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*(color if linear else srgb(color)), 1)
    p.inputs["Metallic"].default_value = metal
    p.inputs["Roughness"].default_value = rough
    p.inputs["Specular IOR Level"].default_value = spec
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = coat_rough
    return m


chrome = material("Chrome", (0.86, 0.86, 0.87), 1.0, 0.09, linear=True)
nickel = material("Nickel", (0.55, 0.55, 0.56), 1.0, 0.30, linear=True)
brushed = material("Brushed", (0.78, 0.78, 0.80), 1.0, 0.32, linear=True)
rubber = material("Rubber", (0.010, 0.010, 0.012), 0.0, 0.45, linear=True)
dip_red = material("Dip red", (190, 34, 42), 0.0, 0.32, 0.4)
dip_nub = material("Dip nub", (236, 232, 230), 0.0, 0.40)


def wx(x):
    return (x - W / 2) * U


def wy(y):
    return (HT / 2 - y) * U


# --- mesh helpers -------------------------------------------------------------------------------------------------
def finish(o, name, mat, bevel=0.0, seg=4):
    o.name = name
    o.data.materials.append(mat)
    if bevel:
        mod = o.modifiers.new("Edge", "BEVEL")
        mod.width, mod.segments = bevel, seg
        o.modifiers.new("Normals", "WEIGHTED_NORMAL").keep_sharp = True
    return o


def box(name, loc, dims, mat, bevel=0.03, seg=4):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, name, mat, bevel, seg)


def cyl(name, loc, r, h, mat, rot=(0, 0, 0), bevel=0.012, n=96):
    bpy.ops.mesh.primitive_cylinder_add(vertices=n, radius=r, depth=h, location=loc, rotation=rot)
    o = bpy.context.object
    for f in o.data.polygons:
        f.use_smooth = len(f.vertices) == 4
    return finish(o, name, mat, bevel)


def lathe(name, x, y, z0, prof, mats, knurl=0, depth=0.0, seg=None, power=1.0):
    """Turned part from (z, r, knurl weight[, material index]) rings."""
    seg = seg or max(180, min(720, knurl * 10))
    mats = mats if isinstance(mats, (list, tuple)) else [mats]
    bm = bmesh.new()
    loops = []
    for p in prof:
        z, r, kw = p[:3]
        row = []
        for i in range(seg):
            a = i * math.tau / seg
            cut = (0.5 - 0.5 * math.cos(knurl * a)) ** power if knurl else 0
            rr = r * (1 - depth * kw * cut)
            row.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), z)))
        loops.append(row)
    for k, (la, lb) in enumerate(zip(loops, loops[1:])):
        mi = prof[k + 1][3] if len(prof[k + 1]) > 3 else 0
        for i in range(seg):
            j = (i + 1) % seg
            bm.faces.new((la[i], la[j], lb[j], lb[i])).material_index = mi
    cap = bm.verts.new((0, 0, prof[-1][0] + 0.0004))
    mi = prof[-1][3] if len(prof[-1]) > 3 else 0
    for i in range(seg):
        bm.faces.new((loops[-1][i], loops[-1][(i + 1) % seg], cap)).material_index = mi
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for f in me.polygons:
        f.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(36))
    o = bpy.data.objects.new(name, me)
    o.location = (x, y, z0)
    scene.collection.objects.link(o)
    for m in mats:
        me.materials.append(m)
    return o


def slab_mesh(name, w, l, h, r, mat, bevel):
    """A box with round vertical corners (radius r) and a rolled top edge."""
    bm = bmesh.new()
    n = 14
    pts = []
    for cx, cy, a0 in ((w / 2 - r, l / 2 - r, 0), (-w / 2 + r, l / 2 - r, 90), (-w / 2 + r, -l / 2 + r, 180), (w / 2 - r, -l / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    vs = [bm.verts.new((x, y, 0)) for x, y in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, 0, h), verts=[v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(40))
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    me.materials.append(mat)
    mod = o.modifiers.new("Rolled edge", "BEVEL")
    mod.width, mod.segments, mod.limit_method, mod.angle_limit = bevel, 10, "ANGLE", math.radians(50)
    o.modifiers.new("Normals", "WEIGHTED_NORMAL").keep_sharp = True
    return o


# --- the enclosure material ---------------------------------------------------------------------------------------
FIN = {"powder": dict(rough=0.46, coat=0.10, spec=0.32, bump=0.16, scale=70), "gloss": dict(rough=0.32, coat=0.80, spec=0.45, bump=0.02, scale=20),
       "satin": dict(rough=0.42, coat=0.35, spec=0.40, bump=0.05, scale=60), "flake": dict(rough=0.30, coat=0.90, spec=0.5, bump=0.0, scale=60, flake=1),
       "hammer": dict(rough=0.30, coat=0.55, spec=0.45, bump=0.30, scale=16), "brushed": dict(rough=0.34, coat=0.0, spec=0.5, bump=0.06, scale=50, metal=0.92)}


def tex(nt, path, vec, data=False, ext="CLIP"):
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(str(path), check_existing=True)
    if data:
        t.image.colorspace_settings.name = "Non-Color"
    t.extension, t.interpolation = ext, "Cubic"
    nt.links.new(vec, t.inputs["Vector"])
    return t


def math_node(nt, op, a, b):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate((a, b)):
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs["Value"]


def mix_col(nt, fac, a, b):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    for sock, v in (("Factor", fac), ("A", a), ("B", b)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[sock])
        else:
            n.inputs[sock].default_value = v if sock == "Factor" else (*srgb(v), 1)
    return n.outputs["Result"]


def slab_material(s):
    f = {**FIN[s.get("finish", "powder")], **s.get("finish_opts", {})}
    m = material("Enamel " + s["id"], s["color"], f.get("metal", 0.0), f["rough"], f["coat"], f["spec"], coat_rough=0.10)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    mp = nt.nodes.new("ShaderNodeMapping")                       # world inches -> the page's 0..1
    mp.inputs["Location"].default_value = (0.5, 0.5, 0)
    mp.inputs["Scale"].default_value = (1 / (W * U), 1 / (HT * U), 1)
    nt.links.new(geo.outputs["Position"], mp.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["True Normal"], sep.inputs["Vector"])
    top = nt.nodes.new("ShaderNodeMapRange")
    top.inputs["From Min"].default_value, top.inputs["From Max"].default_value = 0.55, 0.92
    nt.links.new(sep.outputs["Z"], top.inputs["Value"])
    pr = tex(nt, JOB / "print.png", mp.outputs["Vector"])
    ink = math_node(nt, "MULTIPLY", pr.outputs["Alpha"], top.outputs["Result"])
    base = s["color"]
    if s.get("color2"):                                          # a slow fade down the face
        grad = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(geo.outputs["Position"], grad.inputs["Vector"])
        r = nt.nodes.new("ShaderNodeMapRange")
        r.inputs["From Min"].default_value = wy(s["rect"][1])
        r.inputs["From Max"].default_value = wy(s["rect"][1] + s["rect"][3])
        nt.links.new(grad.outputs["Y"], r.inputs["Value"])
        base = mix_col(nt, r.outputs["Result"], s["color"], s["color2"])
    rough = f["rough"]
    if f.get("flake"):
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = float(f.get("flake_scale", 95))
        nt.links.new(geo.outputs["Position"], vor.inputs["Vector"])
        sp = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(vor.outputs["Color"], sp.inputs["Color"])
        spark = nt.nodes.new("ShaderNodeMapRange")
        spark.inputs["From Min"].default_value, spark.inputs["From Max"].default_value = 0.72, 1.0
        nt.links.new(sp.outputs["Red"], spark.inputs["Value"])
        fk = math_node(nt, "MULTIPLY", spark.outputs["Result"], float(f.get("flake_amount", 0.55)))
        c0 = s.get("flake_color") or [min(255, int(v * 1.25 + 40)) for v in s["color"]]
        base = mix_col(nt, fk, base, c0)
        nt.links.new(math_node(nt, "MULTIPLY", fk, math_node(nt, "SUBTRACT", 1.0, ink)), p.inputs["Metallic"])
    col = mix_col(nt, ink, base, pr.outputs["Color"])
    nt.links.new(col, p.inputs["Base Color"])
    if f.get("metal"):                                           # ink on bare metal is paint, not metal
        nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SUBTRACT", 1.0, ink), f["metal"]), p.inputs["Metallic"])
    if (JOB / "foil.png").exists():                              # hot-stamped foil: metallic ink
        fo = tex(nt, JOB / "foil.png", mp.outputs["Vector"])
        fa = math_node(nt, "MULTIPLY", fo.outputs["Alpha"], top.outputs["Result"])
        col = mix_col(nt, fa, col, fo.outputs["Color"])
        nt.links.new(col, p.inputs["Base Color"])
        nt.links.new(math_node(nt, "MULTIPLY", fa, 0.85), p.inputs["Metallic"])
        rn = nt.nodes.new("ShaderNodeMapRange")
        rn.inputs["To Min"].default_value, rn.inputs["To Max"].default_value = rough, 0.28
        nt.links.new(fa, rn.inputs["Value"])
        nt.links.new(rn.outputs["Result"], p.inputs["Roughness"])
    nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", ink, .96)), f["coat"]), p.inputs["Coat Weight"])
    nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", ink, .92)), f["spec"]), p.inputs["Specular IOR Level"])
    glow = s.get("ink_glow", 0.20)                               # keeps print crisp at screen size
    nt.links.new(col, p.inputs["Emission Color"])
    nt.links.new(math_node(nt, "MULTIPLY", ink, glow), p.inputs["Emission Strength"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = f["scale"]
    nz.inputs["Detail"].default_value = 1
    if s.get("finish") == "brushed":                             # hair lines along the face
        st = nt.nodes.new("ShaderNodeMapping")
        st.inputs["Scale"].default_value = (0.02, 5.0, 1.0)
        nt.links.new(geo.outputs["Position"], st.inputs["Vector"])
        nt.links.new(st.outputs["Vector"], nz.inputs["Vector"])
    else:
        nt.links.new(geo.outputs["Position"], nz.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = f["bump"]
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    normal = bump.outputs["Normal"]
    if (JOB / "relief.png").exists():                            # raised (white) and sunk (black) parts of the print
        rel = tex(nt, JOB / "relief.png", mp.outputs["Vector"], True, "EXTEND")
        b2 = nt.nodes.new("ShaderNodeBump")
        b2.inputs["Strength"].default_value = 0.85
        b2.inputs["Distance"].default_value = 0.03
        nt.links.new(rel.outputs["Color"], b2.inputs["Height"])
        nt.links.new(normal, b2.inputs["Normal"])
        normal = b2.outputs["Normal"]
    nt.links.new(normal, p.inputs["Normal"])
    return m


# --- knobs ----------------------------------------------------------------------------------------------------------
def knob_profile(st, R):
    """(rings, flutes, flute depth, pointer path [(r, z)...]) in inches. R = the widest radius."""
    k, h = st["shape"], st["height"]
    c = st.get("cap", 0.72) * R
    if k == "dome":                       # knurled skirt, step, smooth crowned cap (Pearl)
        hs = h * 0.62
        prof = [(0, R * .985, 1), (hs * .12, R, 1), (hs * .86, R, 1), (hs, R * .955, .4), (hs + .004, R * .93, 0), (hs + .004, c * 1.05, 0, 1), (hs + .002, c * 1.01, 0, 1), (h * .86, c, 0, 1)]
        for i in range(1, 11):
            t = i / 10 * math.pi / 2
            prof.append((h * .86 + h * .14 * math.sin(t), max(c * (.10 + .90 * math.cos(t)) if i < 10 else c * .10, .001), 0, 1))
        path = [(c * .10, h), (c * .55, h * .972), (c * .84, h * .93), (c * .985, h * .87), (c, h * .70)]
        return prof, st.get("flutes", 60), .045, path
    if k == "spun":                       # turned metal: knurled wall, flat top with concentric cuts (Gold, copper)
        prof = [(0, R * .99, 1), (h * .08, R, 1), (h * .84, R * .985, 1), (h * .93, R * .95, 0), (h, R * .90, 0, 1)]
        r, n = R * .88, 13
        for i in range(n):
            rr = r * (1 - i / n)
            prof += [(h - .001, rr, 0, 1), (h - .010, rr - r * .018, 0, 1), (h - .001, rr - r * .036, 0, 1)]
        path = [(R * .16, h + .002), (R * .90, h + .002), (R * .97, h * .90), (R, h * .45)]
        return prof, st.get("flutes", 72), .040, path
    if k == "fluted":                     # tall scalloped plastic knob on a skirt (Davies)
        hs = h * .24
        prof = [(0, R, 0), (hs * .7, R * .985, 0), (hs, R * .90, 0), (hs + .01, c * 1.08, 1), (h * .84, c * .98, 1), (h * .95, c * .93, .5), (h, c * .82, 0, 1), (h + .001, c * .3, 0, 1)]
        path = [(c * .08, h + .003), (c * .82, h + .003), (c * .95, h * .92), (c * 1.02, h * .55), (c * 1.08, hs + .012), (R * .90, hs + .002)]
        return prof, st.get("flutes", 9), .10, path
    if k == "ring":                       # serrated ring with a smaller dome (Ghost)
        hs = h * .80
        prof = [(0, R * .975, 1), (.02, R, 1), (hs * .70, R, 1), (hs, R * .90, 1), (hs, c * 1.04, 0), (hs - .012, c, 0, 1), (hs + h * .10, c * .98, 0, 1)]
        for i in range(1, 9):
            t = i / 8 * math.pi / 2
            prof.append((hs + h * .12 + h * .08 * math.sin(t), max(c * .93 * math.cos(t), .002), 0, 1))
        path = [(c * .1, h), (c * .9, hs + h * .13), (c * 1.02, hs + .004), (R * .9, hs + .003), (R * .98, hs * .74)]
        return prof, st.get("flutes", 52), .055, path
    raise SystemExit("s3_bake: unknown knob shape %r (dome, spun, fluted, ring)" % k)


_mats = {}


def knob_mats(name, st):
    if name not in _mats:
        def mk(tag, c):
            met = st.get(tag + "_metal", st.get("metal", 0.0))
            return material("Knob %s %s" % (name, tag), c, met, st.get("rough", 0.28 if met else 0.20), 0.0 if met else st.get("coat", 0.8))
        _mats[name] = [mk("skirt", st["skirt"]), mk("cap", st.get("cap_color", st["skirt"]))]
    return _mats[name]


def toggle_base(x, y, z, s):
    R = 22 * U * 1.02 * s
    lathe("Tog washer", x, y, z, [(0, R, 1), (.026, R, 1), (.040, R * .86, 0)], nickel, 40, .07)
    cyl("Tog nut", (x, y, z + .060), R * .78, .048, chrome, (0, 0, math.radians(30)), .008, 6)
    cyl("Tog bushing", (x, y, z + .105), R * .46, .050, chrome)
    cyl("Tog mouth", (x, y, z + .131), R * .29, .005, rubber, bevel=0)


def bat(x, y, z, pos, s):
    ang = pos * math.radians(44)
    pivot = Vector((x, y, z + .105))
    d = Vector((math.sin(ang), 0, math.cos(ang)))
    a = cyl("Bat", pivot + d * .130 * s, .045 * s, .26 * s, chrome, (0, ang, 0), .010, 40)
    b = cyl("Bat root", pivot + d * .03, .060 * s, .05, chrome, (0, ang, 0), .014, 40)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=20, radius=.074 * s, location=pivot + d * .265 * s)
    c = finish(bpy.context.object, "Bat ball", chrome)
    for f in c.data.polygons:
        f.use_smooth = True
    return [a, b, c]


def emit(name, color, strength):
    top = max(color[:3])
    color = [top * (v / top) ** 1.7 for v in color[:3]]           # a lit lens is purer than its nominal colour
    m = material(name, color, 0, .2, .5)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Emission Color"].default_value = (*srgb(color), 1)
    p.inputs["Emission Strength"].default_value = strength
    return m


# --- the desk --------------------------------------------------------------------------------------------------------
TW, TH = 18 * .78, 10 * .78
wood = material("Butcher block", (112, 80, 54), 0, .6, .10, coat_rough=.34)
wn = wood.node_tree
wb = wn.nodes["Principled BSDF"]
geo = wn.nodes.new("ShaderNodeNewGeometry")
mp = wn.nodes.new("ShaderNodeMapping")
mp.inputs["Location"].default_value = (.5, .5, 0)
mp.inputs["Scale"].default_value = (1 / TW, 1 / TH, 1)
wn.links.new(geo.outputs["Position"], mp.inputs["Vector"])
wc = tex(wn, DESKDIR / "desk_albedo.png", mp.outputs["Vector"], ext="REPEAT")
wh = tex(wn, DESKDIR / "desk_height.png", mp.outputs["Vector"], True, "REPEAT")
hs = wn.nodes.new("ShaderNodeHueSaturation")
hs.inputs["Value"].default_value = SC.get("desk_value", 1.0)
wn.links.new(wc.outputs["Color"], hs.inputs["Color"])
wn.links.new(hs.outputs["Color"], wb.inputs["Base Color"])
bp = wn.nodes.new("ShaderNodeBump")
bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = .22, .012
wn.links.new(wh.outputs["Color"], bp.inputs["Height"])
wn.links.new(bp.outputs["Normal"], wb.inputs["Normal"])
rg = wn.nodes.new("ShaderNodeMapRange")
rg.inputs["To Min"].default_value, rg.inputs["To Max"].default_value = .68, .50
wn.links.new(wh.outputs["Color"], rg.inputs["Value"])
wn.links.new(rg.outputs["Result"], wb.inputs["Roughness"])
bpy.ops.mesh.primitive_plane_add(size=80)
bpy.context.object.data.materials.append(wood)

# --- build ------------------------------------------------------------------------------------------------------------
Z = {}
for s in SC["slabs"]:
    x, y, w, h = s["rect"]
    o = slab_mesh("Slab " + s["id"], w * U, h * U, s["height"], s.get("radius", 26) * U, slab_material(s), s.get("bevel", .10))
    o.location = (wx(x + w / 2), wy(y + h / 2), .012)
    Z[s["id"]] = s["height"] + .012
    for side, v in s.get("jacks", ()):
        px, jy, zc, rot = wx(x if side < 0 else x + w), wy(v), s["height"] * .52, (0, math.pi / 2, 0)
        for r, t, off, m, n in ((.215, .012, .004, rubber, 96), (.196, .040, .028, chrome, 6), (.140, .044, .066, nickel, 96), (.085, .004, .090, rubber, 96)):
            cyl("Jack", (px + side * off, jy, zc), r, t, m, rot, .004, n)
    for u0, u1 in s.get("dips", ()):
        x0, x1, yb = wx(u0), wx(u1), wy(y)
        zt = Z[s["id"]]
        box("Dip bank", ((x0 + x1) / 2, yb + .012, zt - .16), (x1 - x0, .11, .24), dip_red, .02, 3)
        for k in range(8):
            box("Dip switch", (x0 + (x1 - x0) * (k + .5) / 8, yb + .076, zt - .10), (.062, .05, .085), dip_nub, .008, 2)
    for sx, sy in s.get("screws", ()):
        r = 9 * U
        lathe("Screw", wx(sx), wy(sy), Z[s["id"]], [(0, r, 0), (.02, r * .95, 0), (.034, r * .6, 0)], nickel)

for q in SC.get("windows", ()):                     # value windows: a thin rim round a sunk pane
    z = Z[q["slab"]]
    cx, cy = wx(q["x"]), wy(q["y"])
    ww, wl = q["w"] * U, q["h"] * U
    rim = material("Rim", q.get("rim", (60, 60, 64)), q.get("rim_metal", .0), .35, .3)
    pane = material("Pane", q["color"], 0, .55, .0, .06)
    slab_o = slab_mesh("Window rim", ww + .034, wl + .034, .016, min(ww, wl) * .30 + .016, rim, .005)
    slab_o.location = (cx, cy, z)
    p2 = slab_mesh("Window pane", ww, wl, .0175, min(ww, wl) * .30, pane, .001)
    p2.location = (cx, cy, z)

tops, frames = {}, {}
for k in SC.get("knobs", ()):
    st = SC["styles"][k["style"]]
    R, z = k["d"] / 2 * U, Z[k["slab"]]
    prof, fl, dep, path = knob_profile(st, R)
    cyl("Pot washer", (wx(k["x"]), wy(k["y"]), z + .005), R * .7, .010, nickel, bevel=.002)
    lathe("Knob " + k["id"], wx(k["x"]), wy(k["y"]), z + .010, prof, knob_mats(k["style"], st), fl, dep, power=.7 if st["shape"] == "fluted" else 1.0)
    tops[k["id"]] = (wx(k["x"]), wy(k["y"]), z + .010, path)

for t in SC.get("toggles", ()):
    toggle_base(wx(t["x"]), wy(t["y"]), Z[t["slab"]], t.get("s", 1.0))

for q in SC.get("stomps", ()):
    x, y, z, R = wx(q["x"]), wy(q["y"]), Z[q["slab"]], q["d"] / 2 * U
    cap = material("Stomp cap", q["cap"], q.get("cap_metal", 0), .25, .5) if q.get("cap") else brushed
    cyl("Stomp washer", (x, y, z + .010), R, .020, nickel, bevel=.005)
    cyl("Stomp nut", (x, y, z + .050), R * .96, .066, chrome, (0, 0, math.radians(30)), .012, 6)
    cyl("Stomp gap", (x, y, z + .087), R * .76, .010, rubber, bevel=0)
    lathe("Stomp bezel", x, y, z + .08, [(0, R * .72, 0), (.060, R * .71, 0), (.078, R * .64, 0), (.070, R * .56, 0), (.040, R * .54, 0)], chrome)
    lathe("Stomp cap", x, y, z + .08, [(0, R * .52, 0), (.096, R * .52, 0), (.112, R * .47, 0), (.118, R * .30, 0), (.121, R * .10, 0)], cap)

lens = {}
lens_off = material("Lens off", SC.get("lens_off", (52, 34, 36)), 0, .10, .8)
for q in SC.get("leds", ()):
    x, y, z, r = wx(q["x"]), wy(q["y"]), Z[q["slab"]], q.get("r", 8.5) * U
    R = r * 1.6
    lathe("LED bezel", x, y, z, [(0, R, 0), (.028, R * .97, 0), (.052, R * .80, 0), (.052, r * 1.22, 0), (.022, r * 1.05, 0)], chrome)
    lens[q["id"]] = lathe("LED lens", x, y, z, [(0, r, 0), (.026, r, 0), (.044, r * .78, 0), (.054, r * .36, 0)], lens_off)

caps = {}
key_top = {}
for q in SC.get("keys", ()):                        # push keys: "d" = round, "w" + "h" = rectangular
    x, y, z = wx(q["x"]), wy(q["y"]), Z[q["slab"]]
    m = material("Key", q["color"], 0, .34, .35)
    lit = emit("Key lit", q["lit"], q.get("glow", .75))
    if "d" in q:
        R = q["d"] / 2 * U
        lathe("Key ring", x, y, z, [(0, R, 0), (.05, R * .99, 0), (.085, R * .93, 0), (.085, R * .87, 0), (.05, R * .84, 0)], nickel if q.get("ring", 1) else rubber)
        o = lathe("Key cap", x, y, z, [(.02, R * .82, 0), (.09, R * .81, 0), (.112, R * .75, 0), (.115, R * .4, 0)], m)
    else:
        ww, wl = q["w"] * U, q["h"] * U
        well = slab_mesh("Key well", ww, wl, .030, q.get("radius", 9) * U, rubber, .008)
        well.location = (x, y, z)
        o = slab_mesh("Key cap", ww - .05, wl - .05, .115, max(2, q.get("radius", 9) - 2) * U, m, .022)
        o.location = (x, y, z)
    caps[q["id"]] = (o, m, lit)
    key_top[q["id"]] = (x, y, z + .115)

# faders: a slot in the plate; the cap is rendered at mid travel in bat0 only and cut out by the runner
fcaps = []
for q in SC.get("faders", ()):
    x, y0, y1, z = wx(q["x"]), wy(q["y0"]), wy(q["y1"]), Z[q["slab"]]
    slot = slab_mesh("Fader slot", .085, y0 - y1 + .1, .010, .04, rubber, .002)
    slot.location = (x, (y0 + y1) / 2, z)


def fader_caps():
    out = []
    for q in SC.get("faders", ()):
        x, ym, z = wx(q["x"]), (wy(q["y0"]) + wy(q["y1"])) / 2, Z[q["slab"]]
        w, h = q["w"] * U, q["h"] * U
        body = material("Fader cap", q["color"], q.get("metal", 0), .28, .4)
        b = slab_mesh("Fader body", w, h, .24, .05, body, .035)
        b.location = (x, ym, z + .03)
        ln = box("Fader line", (x, ym, z + .272), (w * .94, .034, .008), emit("Fader ink", q["line"], .5), 0)
        out += [b, ln]
        for k in (-1, 1):
            out.append(box("Fader grip", (x, ym + k * h * .27, z + .272), (w * .90, .022, .006), rubber, 0))
    return out


# --- light, camera ------------------------------------------------------------------------------------------------------
def area(name, loc, power, color, size, height):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.rotation_euler = (Vector((0, 0, .8)) - o.location).to_track_quat("-Z", "Y").to_euler()
    o.data.energy, o.data.color, o.data.shape = power, color, "RECTANGLE"
    o.data.size, o.data.size_y = size, height


KEY = SC.get("key", 1.0)
area("Key", (-13.5, 4.5, 11.5), 3300 * KEY, (1.0, .97, .92), 9, 7)       # low enough that no flat top mirrors it at the lens
area("Front", (1.0, -12, 7.5), 520 * KEY, (1.0, .98, .95), 13, 3)
area("Right", (12, 1, 6.5), 620 * KEY, (.86, .92, 1.0), 4, 6)
area("Back", (0, 12, 7.5), 620 * KEY, (1.0, .92, .82), 13, 1.2)

tilt = math.radians(CAM["tilt"])
view = Vector((0, -math.sin(tilt), math.cos(tilt)))
target = Vector((0, 0, .8))
bpy.ops.object.camera_add(location=target + view * CAM["dist"])
cam = bpy.context.object
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
cam.data.lens = 36 * CAM["dist"] / (W * U) * CAM["zoom"]
cam.data.shift_x, cam.data.shift_y = CAM.get("sx", 0), CAM.get("sy", 0)
scene.camera = cam
bpy.context.view_layer.update()


def px(p):
    v = world_to_camera_view(scene, cam, Vector(p))
    return [round(W * v.x, 2), round(HT * (1 - v.y), 2)]


A = {"slabs": {}, "knobs": {}, "leds": {}, "keys": {}, "toggles": {}, "stomps": {}, "faders": {}, "camera": CAM, "tilt": CAM["tilt"]}
ext = []
for s in SC["slabs"]:
    x, y, w, h = s["rect"]
    A["slabs"][s["id"]] = dict(rect=s["rect"], quad=[px((wx(a), wy(b), Z[s["id"]])) for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))])
    ext += [px((wx(a), wy(b), z)) for a in (x, x + w) for b in (y, y + h) for z in (0, Z[s["id"]])]
A["extent"] = [min(p[0] for p in ext), min(p[1] for p in ext), max(p[0] for p in ext), max(p[1] for p in ext)]
for k in SC.get("knobs", ()):
    x, y, z, path = tops[k["id"]]
    R, zt = k["d"] / 2 * U, path[0][1] + z
    A["knobs"][k["id"]] = dict(c=px((x, y, zt)), ex=px((x + R, y, zt)), ey=px((x, y + R, zt)), ez=px((x, y, zt - R)), style=k["style"], d=k["d"],
                               path=[(r / R, (path[0][1] - q) / R) for r, q in path])
for t in SC.get("toggles", ()):
    A["toggles"][t["id"]] = px((wx(t["x"]), wy(t["y"]), Z[t["slab"]] + .16))
for q in SC.get("leds", ()):
    A["leds"][q["id"]] = px((wx(q["x"]), wy(q["y"]), Z[q["slab"]] + .045))
for q in SC.get("stomps", ()):
    A["stomps"][q["id"]] = px((wx(q["x"]), wy(q["y"]), Z[q["slab"]] + .16))
for i, p in key_top.items():
    A["keys"][i] = px(p)
for q in SC.get("faders", ()):
    zf = Z[q["slab"]] + .27
    A["faders"][q["id"]] = dict(top=px((wx(q["x"]), wy(q["y0"]), zf)), bottom=px((wx(q["x"]), wy(q["y1"]), zf)))

# --- what does the hardware hide? a ray from the lens to a grid of points on every printed word, bats in all positions
bats_all = [b for t in SC.get("toggles", ()) for p in t["pos"] for b in bat(wx(t["x"]), wy(t["y"]), Z[t["slab"]], p, t.get("s", 1.0))]
bats_all += fader_caps() if CHECK or True else []
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
hidden = []
eye = cam.location
for t in SC.get("texts", ()):
    x0, y0, x1, y1 = t["box"]
    nx, ny = max(6, int((x1 - x0) / 3)), 7
    hit, who = 0, {}
    for i in range(nx):
        for j in range(ny):
            pt = Vector((wx(x0 + (x1 - x0) * (i + .5) / nx), wy(y0 + (y1 - y0) * (j + .5) / ny), Z[t["slab"]] + .0195))
            d = pt - eye
            ok, loc, _, _, o, _ = scene.ray_cast(dg, eye, d.normalized(), distance=d.length - .004)
            if ok:
                hit += 1
                who[o.name.split(".")[0]] = who.get(o.name.split(".")[0], 0) + 1
    if hit:
        hidden.append(dict(text=t["t"], box=t["box"], part=round(hit / (nx * ny), 3), by=max(who, key=who.get)))
A["hidden_text"] = hidden
for b in bats_all:
    bpy.data.objects.remove(b, do_unlink=True)
(OUT / "anchors.json").write_text(json.dumps(A, indent=1), encoding="utf-8")
print("S3 EXTENT", [round(v) for v in A["extent"]])
if CHECK:
    sys.exit(0)


def render(name):
    scene.render.filepath = str(OUT / (name + ".png"))
    bpy.ops.render.render(write_still=True)


for f in OUT.glob("*.png"):
    f.unlink()
render("base")
if DRAFT:                                            # one picture with everything on it, to judge the look
    for t in SC.get("toggles", ()):
        bat(wx(t["x"]), wy(t["y"]), Z[t["slab"]], t["pos"][min(1, len(t["pos"]) - 1)], t.get("s", 1.0))
    fader_caps()
    for q in SC.get("leds", ()):
        if q["colors"]:
            lens[q["id"]].data.materials[0] = emit("Lit", q["colors"][0], 2.6)
    render("draft")
    sys.exit(0)
for k in range(max([len(t["pos"]) for t in SC.get("toggles", ())] + [1 if SC.get("faders") else 0])):
    objs = [b for t in SC.get("toggles", ()) if k < len(t["pos"]) for b in bat(wx(t["x"]), wy(t["y"]), Z[t["slab"]], t["pos"][k], t.get("s", 1.0))]
    if k == 0:
        objs += fader_caps()
    render("bat%d" % k)
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
for k in range(max([len(q["colors"]) for q in SC.get("leds", ())] + [1 if caps else 0])):
    for q in SC.get("leds", ()):
        if k < len(q["colors"]):
            lens[q["id"]].data.materials[0] = emit("Lit", q["colors"][k], 2.6)
    for o, _, lit in caps.values():
        o.data.materials[0] = lit
    render("lit%d" % (k + 1))
