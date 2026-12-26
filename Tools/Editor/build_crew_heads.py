# Step 2 of the crew: finished heads from make_crew_people.py's meshes. One person per process:
#   blender -b --python Tools/Editor/build_crew_heads.py -- <Commander|Pilot|Engineer|Scientist>
# Skin is painted per texel from a baked position map (lips, cheeks, stubble, pores -> albedo, normal,
# roughness); brows and lashes are real hairs; a communications cap covers the scalp.
# Output Saved/Crew/Out/<Name>.glb + T_Crew_<Name>_{D,N,M}.png, T_Crew_<Name>_Eye.png. See CLAUDE.md "Crew".
import json
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC, OUT = os.path.join(ROOT, "Saved", "Crew"), os.path.join(ROOT, "Saved", "Crew", "Out")
os.makedirs(OUT, exist_ok=True)
NAME = sys.argv[sys.argv.index("--") + 1]
# skin (sRGB), lips (sRGB), iris (sRGB), hair (linear), stubble 0..1, brow weight, cap accents
WHO = {
    "Commander": dict(skin=(178, 128, 96), lips=(150, 84, 76), iris=(74, 44, 26), hair=(.012, .008, .006), stubble=0, brow=.62, seed=3),
    "Pilot": dict(skin=(214, 168, 140), lips=(176, 112, 102), iris=(92, 118, 128), hair=(.05, .028, .014), stubble=.55, brow=1.0, seed=5),
    "Engineer": dict(skin=(112, 74, 54), lips=(112, 66, 60), iris=(50, 30, 20), hair=(.006, .005, .004), stubble=.4, brow=1.0, seed=7),
    "Scientist": dict(skin=(222, 180, 150), lips=(186, 108, 104), iris=(60, 38, 24), hair=(.008, .006, .006), stubble=0, brow=.55, seed=9),
}[NAME]
rng = random.Random(WHO["seed"])
N = 2048

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=os.path.join(SRC, "Person_Head.fbx"))
src = next(o for o in bpy.data.objects if o.type == "MESH")
me = src.data
M = src.matrix_world
co = np.array([M @ v.co for v in me.vertices])          # metres, face toward -Y
mats = np.array([p.material_index for p in me.polygons])
L = np.array(json.load(open(os.path.join(SRC, "Person_landmarks.json")))) / 100.0
L[:, 1] *= -1.0                                          # to Blender: forward is -Y

# ---- the face: landmark groups moved (outward, forward, up; cm) and blended over the skin, then proportions
GROUPS = {
    "jaw": (21, 28, 46), "chin": (62, 3, 8), "chinw": (30, 43), "cheek": (41, 23), "bone": (73, 75), "nosetip": (64, 65), "nosew": (74, 45),
    "bridge": (6, 40, 59), "brow": (24, 26, 25), "upperlip": (5, 31, 9), "lowerlip": (4, 16), "mouthc": (32,), "forehead": (7, 27), "temple": (42,),
}
SHAPE = {
    "Commander": ((.965, 1, 1.0), {"jaw": (-.5, 0, .1), "chin": (0, .1, .15), "chinw": (-.35, 0, .1), "bone": (.25, .1, .1), "nosetip": (0, -.1, .15), "nosew": (-.22, 0, 0),
                  "bridge": (-.1, .25, 0), "brow": (0, -.2, .15), "upperlip": (0, .18, .10), "lowerlip": (0, .2, -.12), "forehead": (0, .15, 0)}),
    "Pilot": ((.98, 1, 1.05), {"jaw": (.55, .1, -.3), "chin": (0, .6, -.4), "chinw": (.45, .3, -.3), "cheek": (-.25, -.15, 0), "bone": (.2, 0, 0), "nosetip": (0, .5, -.15), "nosew": (-.12, 0, 0),
              "bridge": (.05, .6, 0), "brow": (0, .5, -.2), "upperlip": (0, -.15, -.06), "lowerlip": (0, -.1, .06), "mouthc": (.25, 0, 0), "forehead": (0, -.3, 0)}),
    "Engineer": ((1.045, 1, 1.0), {"jaw": (.6, 0, -.2), "chin": (0, .2, -.35), "chinw": (.4, .1, -.2), "cheek": (.4, .2, 0), "bone": (.1, .1, 0), "nosetip": (0, .05, -.15), "nosew": (.42, .15, 0),
                 "bridge": (.12, -.2, 0), "brow": (.05, .35, -.05), "upperlip": (.05, .4, .14), "lowerlip": (.05, .45, -.18), "mouthc": (.4, 0, 0)}),
    "Scientist": ((1.01, 1, .955), {"jaw": (-.3, 0, .3), "chin": (0, -.1, .35), "chinw": (-.2, -.1, .2), "cheek": (.35, .3, .05), "bone": (.45, .25, 0), "nosetip": (0, -.55, .2), "nosew": (.05, 0, 0),
                  "bridge": (.1, -.45, 0), "brow": (0, -.2, .1), "upperlip": (0, .14, .06), "lowerlip": (0, .16, -.06), "mouthc": (-.3, 0, 0)}),
}[NAME]
move = np.zeros_like(L)
for grp, (o_, f_, u_) in SHAPE[1].items():
    for i in GROUPS[grp]:
        for j, q in enumerate(L):
            if abs(abs(q[0]) - abs(L[i][0])) < .0015 and abs(q[1] - L[i][1]) < .002 and abs(q[2] - L[i][2]) < .002:
                move[j] = np.array([0 if abs(q[0]) < .003 else math.copysign(o_, q[0]), -f_, u_]) / 100
kern = lambda A_, B_: np.exp(-((A_[:, None] - B_[None]) ** 2).sum(-1) / .021 ** 2)
wts = np.linalg.solve(kern(L, L) + .35 * np.eye(len(L)), move)
is_skin = np.zeros(len(co), bool)
for p in me.polygons:
    if p.material_index == 0:
        is_skin[list(p.vertices)] = True
co[is_skin] += np.concatenate([kern(c_, L) @ wts for c_ in np.array_split(co[is_skin], 8)])
L = L + kern(L, L) @ wts
pivot = np.array([0, 0, L[36][2]])
neck = np.clip((co[:, 2] - (L[12][2] - .02)) / .05, 0, 1)[:, None]    # the neck keeps its size: it meets the collar
co = co + ((co - pivot) * np.array(SHAPE[0]) + pivot - co) * neck
L = (L - pivot) * np.array(SHAPE[0]) + pivot
head_c = Vector((0, 0.005, L[59][2] - 0.012))


def new_mesh(name, faces_mask):
    polys = [p for p, k in zip(me.polygons, faces_mask) if k]
    used = sorted({v for p in polys for v in p.vertices})
    remap = {v: i for i, v in enumerate(used)}
    m = bpy.data.meshes.new(name)
    m.from_pydata([tuple(co[v]) for v in used], [], [[remap[v] for v in p.vertices] for p in polys])
    uv = m.uv_layers.new(name="UVMap")
    s = me.uv_layers[0].data
    k = 0
    for p in polys:
        for li in p.loop_indices:
            uv.data[k].uv = s[li].uv
            k += 1
    m.polygons.foreach_set("use_smooth", [True] * len(m.polygons))
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    return o


zc = np.array([co[list(p.vertices)].mean(0) for p in me.polygons])
skin = new_mesh("Skin", (mats == 0) & (zc[:, 2] > L[12][2] - 0.045) & (np.abs(zc[:, 0]) < 0.12))
bm_weld = skin.modifiers.new("w", "WELD")
bm_weld.merge_threshold = 1e-6
eyes = [new_mesh("Eye%d" % i, mats == i) for i in (3, 4)]

# ---- position map
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 1
img = bpy.data.images.new("pos", N, N, alpha=True, float_buffer=True)
img.colorspace_settings.name = "Non-Color"
mat = bpy.data.materials.new("bake")
mat.use_nodes = True
nt = mat.node_tree
nt.nodes.clear()
geo, em, out, tex = (nt.nodes.new(t) for t in ("ShaderNodeNewGeometry", "ShaderNodeEmission", "ShaderNodeOutputMaterial", "ShaderNodeTexImage"))
off = nt.nodes.new("ShaderNodeVectorMath")
off.inputs[1].default_value = (1, 1, 0)
nt.links.new(geo.outputs["Position"], off.inputs[0])
nt.links.new(off.outputs[0], em.inputs[0])
nt.links.new(em.outputs[0], out.inputs[0])
tex.image = img
nt.nodes.active = tex
skin.data.materials.append(mat)
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = skin
skin.select_set(True)
sc.render.bake.margin = 12
bpy.ops.object.bake(type="EMIT")
px = np.empty(N * N * 4, np.float32)
img.pixels.foreach_get(px)
px = px.reshape(N, N, 4)[::-1]
P = px[..., :3] - np.array([1, 1, 0], np.float32)
inside = px[..., 2] > 0.5
X, Y, Z = P[..., 0], P[..., 1], P[..., 2]


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def field(freq, seed, octaves=3):
    """Smooth 3D value noise at the texels' positions (no seams): freq in cycles per metre."""
    g = np.random.default_rng(seed)
    out_, amp, tot = np.zeros((N, N), np.float32), 1.0, 0.0
    for _ in range(octaves):
        T = g.random(1 << 16).astype(np.float32)
        q = [np.where(inside, a, 0) * freq + 50 * freq for a in (X, Y, Z)]
        i = [np.floor(a).astype(np.int64) for a in q]
        f = [(a - b).astype(np.float32) for a, b in zip(q, i)]
        f = [a * a * (3 - 2 * a) for a in f]
        s = np.zeros((N, N), np.float32)
        for c in range(8):
            d = [(c >> k) & 1 for k in range(3)]
            h = ((i[0] + d[0]) * 73856093 ^ (i[1] + d[1]) * 19349663 ^ (i[2] + d[2]) * 83492791) & 0xFFFF
            s += T[h] * np.prod([f[k] if d[k] else 1 - f[k] for k in range(3)], 0)
        out_ += amp * s
        tot += amp
        amp *= .5
        freq *= 2
    return out_ / tot


def near(p, r, r2=None):
    p = np.asarray(p)
    return 1 - sm(r, r2 or r * 2, np.sqrt((X - p[0]) ** 2 + (Y - p[1]) ** 2 + (Z - p[2]) ** 2))


def both(i, r, r2=None):
    p = L[i]
    return np.maximum(near(p, r, r2), near((-p[0], p[1], p[2]), r, r2))


lin = lambda c: np.array([(v / 255 / 12.92) if v < 10 else ((v / 255 + .055) / 1.055) ** 2.4 for v in c], np.float32)
A = np.broadcast_to(lin(WHO["skin"]), (N, N, 3)).copy()
fine, mid, big = field(1400, 1, 2), field(220, 2), field(45, 3)
A *= (1 + .30 * (big - .5) + .22 * (mid - .5) + .16 * (fine - .5))[..., None]


def mix(mask, colour, k):
    A[:] = A * (1 - (mask * k)[..., None]) + np.asarray(colour, np.float32) * (mask * k)[..., None]


front = Y < head_c.y
red = lin(WHO["skin"]) * np.array([1.12, .66, .62])
mix(both(23, .012, .034) * front, red, .42)              # cheeks
mix(near(L[64], .006, .020), red, .45)                   # nose tip
mix(both(74, .004, .012), red, .35)                      # nostrils
mix(both(36, .006, .018) * (Z < L[36][2]), lin(WHO["skin"]) * np.array([.72, .60, .62]), .40)  # under the eyes
mix(both(19, .001, .005) , red, .6)
ears = sm(.066, .074, np.abs(X))
mix(ears, red, .35)

# Lips: between the upper and lower contours of the landmarks.
cx = L[32][0]
u = np.clip(np.abs(X) / cx, 0, 1.2)
top = np.interp(u, [0, .35, .64, 1.0, 1.2], [L[5][2] - .0006, L[31][2] + .0008, (L[31][2] + L[32][2]) / 2 + .0006, L[32][2], L[32][2] - .004])
bot = np.interp(u, [0, .5, .85, 1.0, 1.2], [L[4][2] - .0005, L[16][2] - .0004, (L[16][2] + L[32][2]) / 2, L[32][2], L[32][2] + .004])
edge = .0009
lips = sm(-edge, edge, top - Z) * sm(-edge, edge, Z - bot) * (Y < L[32][1] + .012) * (np.abs(X) < cx * 1.03)
crease = np.abs(np.sin((X + .0006 * (mid - .5)) * 2 * math.pi / .0021))
mix(lips, lin(WHO["lips"]), .82)
A *= (1 - .12 * lips * crease)[..., None]
seam = np.exp(-((Z - np.interp(u, [0, 1], [L[50][2], L[32][2]])) / .0009) ** 2) * (np.abs(X) < cx * 1.02) * (Y < L[32][1] + .012)
A *= (1 - .55 * seam)[..., None]

# Freckles and moles, few and soft.
spots = np.zeros((N, N), np.float32)
for _ in range(16):
    s = rng.uniform(-1, 1)
    c = np.array([s * .06, 0, L[23][2] + rng.uniform(-.05, .05)])
    y = np.where(inside & (np.abs(X - c[0]) < .002) & (np.abs(Z - c[2]) < .002) & front, Y, 9).min()
    spots = np.maximum(spots, near((c[0], y, c[2]), .0004, rng.uniform(.0008, .0016)) * rng.uniform(.2, .6))
mix(spots, lin(WHO["skin"]) * .35, 1)

# Beard shadow: jaw, chin and upper lip.
if WHO["stubble"]:
    line = np.interp(np.abs(X), [0, .025, .045, .065, .075], [L[5][2] + .010, L[5][2] + .006, L[1][2] + .004, L[21][2] - .004, L[21][2] + .012])
    beard = sm(.006, -.006, Z - line) * sm(L[12][2] - .02, L[12][2] + .015, Z) * (1 - np.clip(lips * 1.5 + seam, 0, 1)) * (Y < .015) * (1 - .5 * near(L[4] - np.array([0, 0, .006]), .003, .008))
    hairs = sm(.60, .74, field(2600, 11, 1))
    mix(beard, lin(WHO["skin"]) * np.array([.55, .60, .68]), .38 * WHO["stubble"])
    mix(beard * hairs, np.array(WHO["hair"]), .60 * WHO["stubble"])

# ---- relief (metres): pores, fine wrinkles, lip creases
texel = np.linalg.norm(np.stack([np.roll(P[..., k], -1, 1) - np.roll(P[..., k], 1, 1) for k in range(3)], -1), axis=-1) / 2
texel = np.clip(np.where(inside, texel, np.median(texel[inside])), 2e-5, 6e-4)
pores = -np.maximum(0, .42 - field(1500, 21, 1)) * (.45 + 1.0 * both(23, .02, .05) + 1.0 * near(L[64], .01, .03))
brow_z = np.interp(np.abs(X), [0, abs(L[26][0]), abs(L[25][0])], [L[24][2], L[26][2], L[25][2]])
fore = sm(.010, .022, Z - brow_z) * (np.abs(X) < .055) * front
lines = -np.exp(-(((Z + .0025 * np.sin(X * 60 + 1) - brow_z) % .0095 - .0047) / .0007) ** 2) * fore * .18
H = (pores * .00010 + (fine - .5) * .00005 + lines * .00035 - .00014 * lips * crease).astype(np.float32)
H[~inside] = 0
gx, gy = (np.roll(H, -1, 1) - np.roll(H, 1, 1)) / (2 * texel), (np.roll(H, -1, 0) - np.roll(H, 1, 0)) / (2 * texel)
n = np.stack([-gx, gy, np.ones_like(gx)], -1)
n /= np.linalg.norm(n, axis=-1, keepdims=True)
rough = .52 + .10 * (mid - .5) - .10 * near(L[64], .008, .025) - .07 * fore - .16 * lips + .06 * both(23, .02, .04)
cav = np.clip(1 + pores * 1.2 - .5 * seam, 0, 1)


def save(name, a, srgb):
    a = np.clip(a, 0, 1)
    if srgb:
        a = np.where(a < .0031308, a * 12.92, 1.055 * np.power(np.maximum(a, 1e-6), 1 / 2.4) - .055)
    h, w = a.shape[:2]
    i = bpy.data.images.new(name, w, h, alpha=False)
    i.colorspace_settings.name = "Non-Color"
    i.pixels.foreach_set(np.concatenate([a, np.ones((h, w, 1))], -1)[::-1].astype(np.float32).ravel())
    i.filepath_raw = os.path.join(OUT, name + ".png")
    i.file_format = "PNG"
    i.save()
    return i


D = save("T_Crew_%s_D" % NAME, A, True)
NM = save("T_Crew_%s_N" % NAME, n * .5 + .5, False)
MR = save("T_Crew_%s_M" % NAME, np.stack([rough, np.zeros_like(rough), cav], -1), False)

# ---- eye texture: 3 cm square looking down the gaze axis
E = 1024
yy, xx = np.mgrid[0:E, 0:E]
ex, ez = (xx - E / 2 + .5) / E * .03, (E / 2 - .5 - yy) / E * .03
r, a = np.hypot(ex, ez), np.arctan2(ez, ex)
g = np.random.default_rng(WHO["seed"])
fib = sum(np.sin(a * k + g.random() * 6.28 + 2.5 * np.sin(r * 900 + g.random() * 6)) * g.random() for k in (23, 37, 51, 74, 97, 131)) / 3.2
R_IRIS, R_PUPIL = .0060, .0021
iris = lin(WHO["iris"])[None, None] * (.75 + .75 * np.clip(fib + .35, 0, 1.4)[..., None]) * (1 + 1.2 * np.exp(-((r - .0030) / .0007) ** 2))[..., None] * np.array([1.05, 1, .9])
sclera = np.array([.60, .57, .53]) * (1 - .25 * sm(.007, .013, r)[..., None] * np.array([.3, 1, 1]))
veins = np.zeros((E, E))
for _ in range(26):
    t0, w = g.random() * 6.28, g.uniform(.3, 1)
    path = t0 + .10 * np.sin(r * g.uniform(600, 1500) + g.random() * 6)
    d = np.abs((a - path + math.pi) % (2 * math.pi) - math.pi) * r
    veins = np.maximum(veins, np.exp(-(d / .00007) ** 2) * sm(.0075, .012, r) * w)
sclera = sclera * (1 - .45 * veins[..., None] * np.array([.1, 1, 1]))
k = sm(R_IRIS + .0003, R_IRIS - .0003, r)[..., None]
eye = sclera * (1 - k) + iris * k
eye *= (1 - .75 * np.exp(-((r - R_IRIS + .0002) / .0005) ** 2))[..., None]
eye *= (1 - .985 * sm(R_PUPIL + .0002, R_PUPIL - .0002, r))[..., None]
EY = save("T_Crew_%s_Eye" % NAME, eye, True)


def slot(name, colour=(.8, .8, .8), rough_=.5, images=None, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = rough_
    b.inputs["Metallic"].default_value = metal
    if images:
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        t.image = images[0]
        images[0].colorspace_settings.name = "sRGB"
        m.node_tree.links.new(t.outputs[0], b.inputs["Base Color"])
        if len(images) > 1:
            t2, nm = m.node_tree.nodes.new("ShaderNodeTexImage"), m.node_tree.nodes.new("ShaderNodeNormalMap")
            t2.image = images[1]
            m.node_tree.links.new(t2.outputs[0], nm.inputs["Color"])
            m.node_tree.links.new(nm.outputs[0], b.inputs["Normal"])
            b.inputs["Subsurface Weight"].default_value = .25
            b.inputs["Subsurface Radius"].default_value = (.009, .003, .0015)
            b.inputs["Subsurface Scale"].default_value = 1
    return m


skin.data.materials.clear()
skin.data.materials.append(slot("SLOT_CREW_Skin", images=(D, NM)))
bpy.context.view_layer.objects.active = skin
bpy.ops.object.modifier_apply(modifier="w")
em_ = slot("SLOT_CREW_Eye", rough_=.05, images=(EY,))
for o in eyes:
    m = o.data
    front_v = min(m.vertices, key=lambda v: v.co.y).co
    c = Vector((np.mean([v.co.x for v in m.vertices]), 0, np.mean([v.co.z for v in m.vertices])))
    for lp in m.loops:
        v = m.vertices[lp.vertex_index].co
        m.uv_layers[0].data[lp.index].uv = (.5 + (v.x - c.x) / .03, .5 + (v.z - c.z) / .03)
    m.materials.append(em_)

# ---- hairs: brows and lashes
dep = bpy.context.evaluated_depsgraph_get()
bvh = BVHTree.FromObject(skin, dep)
hv, hf = [], []


def hair(p, d, normal, length, width, curl):
    side = d.cross(normal).normalized() * width
    i = len(hv)
    a, b = p + d * length * .55 + normal * length * .10, p + d * length + normal * length * curl
    hv.extend([p - side, p + side, a - side * .8, a + side * .8, b])
    hf.extend([(i, i + 1, i + 3, i + 2), (i + 2, i + 3, i + 4)])


def surface(x, z):
    hit = bvh.ray_cast(Vector((x, -.25, z)), Vector((0, 1, 0)))
    return hit[0], hit[1]


for s in (-1, 1):
    a, b, c = Vector(L[24]), Vector(L[26]), Vector(L[25])
    for _ in range(int(420 * WHO["brow"])):
        t = rng.random() ** .85
        q = a.lerp(b, t / .6) if t < .6 else b.lerp(c, (t - .6) / .4)
        half = (.0050 if t < .5 else .0050 * (1 - (t - .5) * 1.5)) * WHO["brow"]
        p, nn = surface(s * (abs(q.x) + rng.gauss(0, .001) + .002), q.z + rng.uniform(-half, half) - .001)
        if not p:
            continue
        ang = math.radians(75 - 95 * t + rng.gauss(0, 13) - (18 if rng.random() < .5 else 0))
        d = Vector((s * math.cos(ang), 0, math.sin(ang)))
        d = (d - nn * d.dot(nn)).normalized()
        hair(p + nn * .0001, d, nn, rng.uniform(.0055, .0095), .00013, .06)
    # lashes along the lids: the skin edge nearest the eyeball, found by marching up and down the eye
    eye_o = max(eyes, key=lambda o: s * np.mean([v.co.x for v in o.data.vertices]))
    ebvh = BVHTree.FromObject(eye_o, dep)
    x0, x1 = abs(L[19][0]) + .002, abs(L[18][0]) - .001
    for _ in range(170):
        t = rng.random()
        x = s * (x0 + (x1 - x0) * t)
        up = rng.random() < .72
        z0 = L[36][2] * .5 + L[37][2] * .5
        for st in range(60):
            z = z0 + (1 if up else -1) * st * .00025
            hs, he = bvh.ray_cast(Vector((x, -.25, z)), Vector((0, 1, 0))), ebvh.ray_cast(Vector((x, -.25, z)), Vector((0, 1, 0)))
            if hs[0] and (not he[0] or hs[0].y < he[0].y):
                d = Vector((s * (t - .45) * .9, -1, .45 if up else -.40)).normalized()
                hair(hs[0], d, Vector((0, 0, 1 if up else -1)), rng.uniform(.0040, .0062) if up else rng.uniform(.002, .003), .00008, .35)
                break
hm = bpy.data.meshes.new("Hair")
hm.from_pydata(hv, [], hf)
hm.uv_layers.new(name="UVMap")
hm.materials.append(slot("SLOT_CREW_Hair", WHO["hair"], .45))
hair_o = bpy.data.objects.new("Hair", hm)
sc.collection.objects.link(hair_o)

# ---- communications cap: a smoothed shell over the skull, open at the face, with ear cups and boom mics
NU, NV = 132, 74
rad = np.zeros((NV + 1, NU))
dirs = np.zeros((NV + 1, NU, 3))
for j in range(NV + 1):
    th = math.pi * .74 * j / NV
    for i in range(NU):
        ph = 2 * math.pi * i / NU
        d = Vector((math.sin(th) * math.sin(ph), -math.sin(th) * math.cos(ph), math.cos(th)))
        dirs[j, i] = d
        hit = bvh.ray_cast(head_c + d * .3, -d)
        rad[j, i] = (hit[0] - head_c).length if hit[0] else .10
for _ in range(40):
    q = np.concatenate([rad[:1], rad, rad[-1:]], 0)
    rad = np.maximum(rad * .0 + (rad * 2 + np.roll(rad, 1, 1) + np.roll(rad, -1, 1) + q[:-2] + q[2:]) / 6, rad * .94)
rad += .0055


def opening(d):
    # an oval: above the brows to under the chin, temple to temple; 1 on its edge
    return math.sqrt((d[0] / .80) ** 2 + ((d[2] + .36) / (.70 if d[2] < -.36 else .74)) ** 2) if d[1] < .05 else 9.0


def is_face(d):
    return opening(d) < 1.0


def is_crown(d):
    return abs(d[0]) < .42 and d[2] > -.2


# Pull the rows nearest each edge onto it, so the edges are curves and not stairs.
kind = np.array([[0 if is_face(d) else (2 if is_crown(d) else 1) for d in row] for row in dirs])
for j in range(1, NV):
    for i in range(NU):
        nb = {kind[j + a, (i + b) % NU] for a in (-1, 0, 1) for b in (-1, 0, 1)}
        if len(nb) < 2:
            continue
        d = dirs[j, i].copy()
        if 0 in nb and .8 < opening(d) < 1.25:
            for _ in range(6):
                f = 1 / opening(d)
                d[0], d[2] = d[0] * f, (d[2] + .36) * f - .36
                d /= np.linalg.norm(d)
        elif 2 in nb and 1 in nb and abs(abs(d[0]) - .42) < .05:
            d[0] = math.copysign(.42, d[0])
            d[1:] *= math.sqrt(1 - .42 ** 2) / np.linalg.norm(d[1:])
        dirs[j, i] = d


cv = [tuple(Vector(head_c) + Vector(dirs[j, i]) * rad[j, i]) for j in range(NV + 1) for i in range(NU)]
cf, cm, cu = [], [], []
for j in range(NV):
    for i in range(NU):
        q = [(j, i), (j + 1, i), (j + 1, (i + 1) % NU), (j, (i + 1) % NU)]
        d = np.mean([dirs[a, b] for a, b in q], 0)
        if is_face(d):
            continue
        cf.append([a * NU + b for a, b in q])
        cm.append(1 if is_crown(d) else 0)  # white crown stripe over dark sides
        cu.append([(b2 / NU * 2.4, a / NV * 1.2) for (a, b), b2 in zip(q, (i, i, i + 1, i + 1))])
capm = bpy.data.meshes.new("Cap")
capm.from_pydata(cv, [], cf)
capm.materials.append(slot("SLOT_HW_FabricDark", (.055, .04, .032), .85))
capm.materials.append(slot("SLOT_HW_FabricWhite", (.75, .74, .71), .85))
uvl = capm.uv_layers.new(name="UVMap")
k_ = 0
for p, mi, u4 in zip(capm.polygons, cm, cu):
    p.material_index, p.use_smooth = mi, True
    for uvv in u4:
        uvl.data[k_].uv = uvv
        k_ += 1
cap = bpy.data.objects.new("Cap", capm)
sc.collection.objects.link(cap)
for t, kw in (("SMOOTH", dict(iterations=2)), ("SOLIDIFY", dict(thickness=.0035, offset=-1.0)), ("BEVEL", dict(width=.0009, segments=2, limit_method="ANGLE"))):
    md = cap.modifiers.new(t, t)
    for a_, b_ in kw.items():
        setattr(md, a_, b_)
# The skin under the cap is never seen.
bm = bmesh.new()
bm.from_mesh(skin.data)
gone = []
for f in bm.faces:
    d = f.calc_center_median() - head_c
    if opening(d.normalized()) > 1.15 and f.calc_center_median().z > L[21][2] - .012:
        gone.append(f)
bmesh.ops.delete(bm, geom=gone, context="FACES")
bm.to_mesh(skin.data)
bm.free()
parts = [skin, hair_o, cap] + eyes


def prim(op, mat_, loc, scale, rot=(0, 0, 0), **kw):
    op(location=loc, rotation=rot, **kw)
    o = bpy.context.object
    o.scale = scale
    o.data.materials.append(mat_)
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    parts.append(o)
    return o


blk = slot("SLOT_HW_Rubber", (.03, .03, .032), .6)
for s in (-1, 1):
    ear = Vector((s * (max(abs(L[38][0]), .075) - .002), -L[38][1] * 0 + .008, L[38][2]))
    prim(bpy.ops.mesh.primitive_uv_sphere_add, capm.materials[0], ear, (.020, .036, .043), segments=24, ring_count=14, radius=1)
    prim(bpy.ops.mesh.primitive_cylinder_add, blk, ear + Vector((s * .0185, 0, 0)), (.019, .019, .003), (0, math.pi / 2, 0), vertices=32, radius=1, depth=1)
    tip = Vector((s * .020, L[62][1] - .012, L[32][2] - .012))
    cur = bpy.data.curves.new("boom", "CURVE")
    cur.dimensions, cur.bevel_depth, cur.bevel_resolution = "3D", .0014, 3
    sp = cur.splines.new("BEZIER")
    sp.bezier_points.add(1)
    for bp, p, hl, hr in ((sp.bezier_points[0], ear + Vector((s * .010, -.012, -.018)), (0, .03, 0), (0, -.045, -.018)), (sp.bezier_points[1], tip, (s * .028, .006, .004), (-s * .01, 0, 0))):
        bp.co, bp.handle_left, bp.handle_right = p, p + Vector(hl), p + Vector(hr)
    b_o = bpy.data.objects.new("boom", cur)
    sc.collection.objects.link(b_o)
    cur.materials.append(blk)
    parts.append(b_o)
    prim(bpy.ops.mesh.primitive_uv_sphere_add, blk, tip, (.008, .0045, .0045), segments=20, ring_count=12, radius=1)

bpy.ops.object.select_all(action="DESELECT")
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = skin
bpy.ops.object.convert(target="MESH")
for o in parts:
    if not o.data.uv_layers:
        o.data.uv_layers.new(name="UVMap")
    o.data.uv_layers[0].name = "UVMap"
bpy.ops.object.join()
head = bpy.context.object
head.name = "SM_Head_" + NAME
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.data.objects):
    if o is not head:
        bpy.data.objects.remove(o)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, NAME + ".blend"))
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, NAME + ".glb"), use_selection=False, export_image_format="NONE", export_yup=True)
print("[crew] %s: %d triangles, slots %s" % (NAME, sum(len(p.vertices) - 2 for p in head.data.polygons), [m.name for m in head.data.materials]))

# ---- preview
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (.35, .38, .42, 1)
for loc, e, sz in (((-.7, -.9, 2.1), 14, .5), ((.9, -.5, 1.7), 5, .5), ((.2, .8, 1.9), 10, .4)):
    l_ = bpy.data.objects.new("l", bpy.data.lights.new("l", "AREA"))
    l_.data.energy, l_.data.size, l_.location = e, sz, loc
    l_.rotation_euler = (head_c - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(l_)
c = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
sc.collection.objects.link(c)
sc.camera = c
c.data.lens = 85
c.location = head_c + Vector((.22, -.78, -.02))
c.rotation_euler = (head_c + Vector((0, 0, -.045)) - c.location).to_track_quat("-Z", "Y").to_euler()
sc.cycles.samples = 20
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 640, 720
sc.render.filepath = os.path.join(OUT, "preview_%s.png" % NAME)
bpy.ops.render.render(write_still=True)
