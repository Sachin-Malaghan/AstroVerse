# Step 3 of the crew: the two pressure suits (our own designs), rigged and animated.
#   blender -b --python Tools/Editor/build_crew_suits.py -- launch|eva [preview]
# The garment is the crew body offset, remeshed, and cloth-simulated with a little too much cloth so it
# buckles into real folds; rings, helmet, backpack and gloves are modelled around it. The head is a
# separate mesh carried by the "head" bone. Output Saved/Crew/Out/Suit_<Launch|Eva>.glb. See CLAUDE.md "Crew".
import math
import os
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, kdtree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hardsurface as hs  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC, OUT = os.path.join(ROOT, "Saved", "Crew"), os.path.join(ROOT, "Saved", "Crew", "Out")
ARGS = sys.argv[sys.argv.index("--") + 1:]
EVA = ARGS[0] == "eva"
NAME = "Eva" if EVA else "Launch"
SOLE = -.024
T0 = time.time()
mark = lambda what: print("[crew] %5.1f s  %s" % (time.time() - T0, what), flush=True)

hs.reset()
for n, c, r, metal in (("Visor", (.95, .62, .20), .06, 1.0), ("Glass", (.8, .9, 1), .02, 0.0)):
    m = bpy.data.materials.new("HW_" + n)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = (*c, 1), r, metal
    if n == "Glass":
        b.inputs["Alpha"].default_value = .10
sc = bpy.context.scene

# ------------------------------------------------------------------ the body and our own light skeleton
bpy.ops.import_scene.fbx(filepath=os.path.join(SRC, "Body.fbx"))
body = next(o for o in bpy.data.objects if o.type == "MESH")
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
J = {b.name: rig.matrix_world @ b.head_local for b in rig.data.bones}
mean = lambda *n: sum((J[x] for x in n), Vector()) / len(n)
BONES = {"root": (Vector(), None), "pelvis": (J["pelvis"], "root"), "spine": (J["spine_01"], "pelvis"), "spine2": (J["spine_03"], "spine"), "chest": (J["spine_05"], "spine2"),
         "neck": (J["neck_01"], "chest"), "head": (J["head"], "neck")}
for s in "lr":
    BONES.update({"clavicle_" + s: (J["clavicle_" + s], "chest"), "upperarm_" + s: (J["upperarm_" + s], "clavicle_" + s), "lowerarm_" + s: (J["lowerarm_" + s], "upperarm_" + s),
                  "hand_" + s: (J["hand_" + s], "lowerarm_" + s), "fingers_" + s: (mean(*["%s_01_%s" % (f, s) for f in ("index", "middle", "ring", "pinky")]), "hand_" + s),
                  "tips_" + s: (mean(*["%s_02_%s" % (f, s) for f in ("index", "middle", "ring", "pinky")]), "fingers_" + s), "thumb_" + s: (J["thumb_02_" + s], "hand_" + s),
                  "thigh_" + s: (J["thigh_" + s], "pelvis"), "calf_" + s: (J["calf_" + s], "thigh_" + s), "foot_" + s: (J["foot_" + s], "calf_" + s), "toe_" + s: (J["ball_" + s], "foot_" + s)})
ORDER = list(BONES)


def own(g):
    side = "_" + g[-1]
    for f in ("index", "middle", "ring", "pinky"):
        if g.startswith(f):
            if g.startswith((f + "toe", )):
                return "toe" + side
            if "metacarpal" in g or "palm" in g or "mcp" in g:
                return "hand" + side
            return ("fingers" if g.startswith(f + "_01") else "tips") + side
    for pre, to in (("thumb_01", "hand"), ("thumb", "thumb"), ("wrist", "hand"), ("hand", "hand"), ("lowerarm", "lowerarm"), ("upperarm", "upperarm"), ("clavicle", "clavicle"),
                    ("thigh", "thigh"), ("calf", "calf"), ("ankle", "calf"), ("foot", "foot"), ("ball", "toe"), ("bigtoe", "toe"), ("littletoe", "toe")):
        if g.startswith(pre):
            return to + side
    return {"spine_01": "spine", "spine_02": "spine", "spine_03": "spine2", "spine_04": "spine2", "spine_05": "chest", "neck_01": "neck", "neck_02": "neck", "head": "head"}.get(
        g if not g.startswith("spine_04") else "spine_04", "pelvis")


MW = body.matrix_world.copy()
BC = np.array([MW @ v.co for v in body.data.vertices])
gmap = [ORDER.index(own(g.name)) for g in body.vertex_groups]
BW = np.zeros((len(BC), len(ORDER)), np.float32)
for v in body.data.vertices:
    for g in v.groups:
        BW[v.index, gmap[g.group]] += g.weight
BW /= np.maximum(BW.sum(1, keepdims=True), 1e-6)
kd = kdtree.KDTree(len(BC))
for i, c in enumerate(BC):
    kd.insert(c, i)
kd.balance()
bodym = bpy.data.meshes.new("skin")
bodym.from_pydata([tuple(c) for c in BC], [], [list(p.vertices) for p in body.data.polygons])
skin = bpy.data.objects.new("skin", bodym)
sc.collection.objects.link(skin)
for o in (body, rig):
    bpy.data.objects.remove(o)
col = lambda *n: [ORDER.index(x) for x in n]
HAND = BW[:, col("hand_l", "hand_r", "fingers_l", "fingers_r", "tips_l", "tips_r", "thumb_l", "thumb_r")].sum(1)
FOOT = BW[:, col("foot_l", "foot_r", "toe_l", "toe_r")].sum(1)
HEAD = np.clip((BC[:, 2] - 1.44) / .02, 0, 1)
sm = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))


def nearest(co, k=6):
    """Interpolated body attributes at points: skin weights, hand, foot, head masks."""
    W, H, F, D = np.zeros((len(co), len(ORDER)), np.float32), np.zeros(len(co)), np.zeros(len(co)), np.zeros(len(co))
    for i, c in enumerate(co):
        hits = kd.find_n(c, k)
        w = np.array([1 / (h[2] + 1e-4) ** 2 for h in hits])
        w /= w.sum()
        ix = [h[1] for h in hits]
        W[i], H[i], F[i], D[i] = w @ BW[ix], w @ HAND[ix], w @ FOOT[ix], w @ HEAD[ix]
    return W, H, F, D


def limb(co, a, b):
    """Along (0..1) and distance from the segment a-b."""
    d = np.array(b - a)
    t = (co - np.array(a)) @ d / (d @ d)
    return t, np.linalg.norm(co - (np.array(a) + np.clip(t, 0, 1)[:, None] * d), axis=1)


def shell(offset, voxel, smooth):
    """The body offset by offset(co, W) metres and remeshed into even quads."""
    m = bodym.copy()
    o = bpy.data.objects.new("shell", m)
    sc.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    md = o.modifiers.new("w", "WELD")
    md.merge_threshold = .0004
    bpy.ops.object.modifier_apply(modifier="w")
    o.data.normals_split_custom_set([(0, 0, 0)] * len(o.data.loops))
    for _ in range(2):
        md = o.modifiers.new("s", "SMOOTH")
        md.iterations = 4
        bpy.ops.object.modifier_apply(modifier="s")
    c = np.array([v.co for v in o.data.vertices])
    n = np.array([v.normal for v in o.data.vertices])
    c = c + n * offset(c)[:, None]
    o.data.vertices.foreach_set("co", c.ravel())
    md = o.modifiers.new("r", "REMESH")
    md.mode, md.voxel_size, md.use_smooth_shade = "VOXEL", voxel, True
    bpy.ops.object.modifier_apply(modifier="r")
    md = o.modifiers.new("s", "CORRECTIVE_SMOOTH")
    md.iterations, md.smooth_type, md.use_only_smooth = smooth, "LENGTH_WEIGHTED", True
    bpy.ops.object.modifier_apply(modifier="s")
    return o


def keep(o, mask):
    """Delete the vertices where mask is False, and any loose bits left inside."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v, k in zip(bm.verts, mask) if not k], context="VERTS")
    seen, groups = set(), []
    for v in bm.verts:
        if v in seen:
            continue
        stack, g = [v], []
        seen.add(v)
        while stack:
            x = stack.pop()
            g.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        groups.append(g)
    big = max(map(len, groups))
    bmesh.ops.delete(bm, geom=[v for g in groups if len(g) < big * .25 for v in g], context="VERTS")
    bm.to_mesh(o.data)
    bm.free()


def coords(o):
    return np.array([v.co for v in o.data.vertices])


arm_t = lambda co, s: limb(co, BONES["upperarm_" + s][0], BONES["lowerarm_" + s][0])
fore_t = lambda co, s: limb(co, BONES["lowerarm_" + s][0], BONES["hand_" + s][0])
thigh_t = lambda co, s: limb(co, BONES["thigh_" + s][0], BONES["calf_" + s][0])
calf_t = lambda co, s: limb(co, BONES["calf_" + s][0], BONES["foot_" + s][0])
on = lambda co, s: co[:, 0] > 0 if s == "l" else co[:, 0] < 0

# ------------------------------------------------------------------ the garment
WRIST, ANKLE = .90, (.52 if EVA else .60)


def thickness(co):
    t = np.full(len(co), .040 if EVA else .016)
    for s in "lr":
        side = on(co, s)
        ta, da = arm_t(co, s)
        tf, df = fore_t(co, s)
        arm = side & (np.minimum(da, df) < .09) & (np.abs(co[:, 0]) > .19)
        t = np.where(arm, (.030 if EVA else .014) - (.008 if EVA else .004) * np.clip(tf, 0, 1), t)
        tc, dc = calf_t(co, s)
        t = np.where((co[:, 2] < .50) & side, (.036 if EVA else .018) - (.006 if EVA else 0) * np.clip(tc, 0, 1), t)
    if EVA:  # hard upper torso
        t += .018 * sm(1.10, 1.20, co[:, 2]) * (np.abs(co[:, 0]) < .19)
    t *= 1 - .6 * sm(1.40, 1.47, co[:, 2])
    return t


suit = shell(thickness, .0085 if EVA else .0078, 10 if EVA else 5)
co = coords(suit)
W, H, F, D = nearest(co)
wr = np.zeros(len(co), bool)
for s in "lr":
    t, _ = fore_t(co, s)
    wr |= on(co, s) & (t > WRIST) & (np.abs(co[:, 0]) > .36)
    t, _ = calf_t(co, s)
    wr |= on(co, s) & (t > ANKLE) & (co[:, 2] < .4)
keep(suit, ~wr & (co[:, 2] < 1.452))
co = coords(suit)

# convolutes: bellows at the joints, so a pressurised limb can bend
nrm = np.array([v.normal for v in suit.data.vertices])
amp, lam = (.0070, .030) if EVA else (.0030, .017)
rib = np.zeros(len(co))
for s in "lr":
    for f, length, spans in ((arm_t, .28, ((.62, 1.25),) if not EVA else ((.52, 1.30),)), (thigh_t, .42, ((.80, 1.14),) if not EVA else ((.74, 1.16),))):
        t, d = f(co, s)
        for a, b in spans:
            w = sm(a, a + .08, t) * sm(b, b - .08, t) * on(co, s) * (d < .16) * (np.abs(co[:, 0]) > (.2 if f is arm_t else 0))
            rib = np.maximum(rib, w * (.5 + .5 * np.sin(t * length / lam * 2 * math.pi)))
co = co + nrm * (rib * amp)[:, None]
suit.data.vertices.foreach_set("co", co.ravel())

mark("shell")
# cloth: slightly too much of it, held at the seams, over the body -> folds
CACHE = os.path.join(SRC, "cloth_%s.npy" % NAME)            # 45 s of simulation: kept while its input is unchanged
KEY = float(np.abs(co).sum()) + len(co) * 1000.0
cached = np.load(CACHE) if os.path.exists(CACHE) else None
if cached is not None and abs(cached[0, 0] - KEY) < 1e-3:
    suit.data.vertices.foreach_set("co", cached[1:].ravel())
elif "nosim" not in ARGS:
    pin = np.zeros(len(co))
    for s in "lr":
        t, _ = fore_t(co, s)
        pin = np.maximum(pin, sm(WRIST - .10, WRIST - .03, t) * on(co, s) * (np.abs(co[:, 0]) > .36))
        t, _ = calf_t(co, s)
        pin = np.maximum(pin, sm(ANKLE - .07, ANKLE - .02, t) * on(co, s) * (co[:, 2] < .4))
    pin = np.maximum(pin, sm(1.405, 1.435, co[:, 2]))
    pin = np.maximum(pin, sm(.45, .9, rib) * .5)
    if EVA:
        pin = np.maximum(pin, sm(1.10, 1.14, co[:, 2]) * (np.abs(co[:, 0]) < .21))
    pin = np.maximum(pin, np.exp(-((co[:, 2] - .985) / .012) ** 2) * (np.abs(co[:, 0]) < .25))
    vg = suit.vertex_groups.new(name="pin")
    for i, p in enumerate(pin):
        if p > .01:
            vg.add([i], float(p), "REPLACE")
    skin.modifiers.new("c", "COLLISION")
    skin.collision.thickness_outer = .004 if not EVA else .014
    cl = suit.modifiers.new("cloth", "CLOTH")
    st = cl.settings
    st.quality, st.mass, st.air_damping = 5, .35, 2.0
    st.tension_stiffness = st.compression_stiffness = 22 if not EVA else 35
    st.shear_stiffness, st.bending_stiffness = 8, (.35 if not EVA else 1.6)
    st.shrink_min = -.085 if not EVA else -.05
    st.vertex_group_mass = "pin"
    st.effector_weights.gravity = .5
    if EVA:
        st.use_pressure, st.uniform_pressure_force = True, .6
    cl.collision_settings.distance_min = .003
    cl.collision_settings.use_self_collision = False
    cl.point_cache.frame_end = 26
    for f in range(1, 27):
        sc.frame_set(f)
    dep = bpy.context.evaluated_depsgraph_get()
    m = bpy.data.meshes.new_from_object(suit.evaluated_get(dep))
    suit.modifiers.clear()
    suit.vertex_groups.clear()
    suit.data = m
    sc.frame_set(1)
    bpy.context.view_layer.objects.active = suit
    md = suit.modifiers.new("s", "SMOOTH")
    md.factor, md.iterations = .5, 2
    bpy.ops.object.modifier_apply(modifier="s")
    np.save(CACHE, np.concatenate([[[KEY, 0, 0]], coords(suit)]))

mark("cloth")
parts = [suit]
MATI = {}


def mat_index(o, look):
    m = bpy.data.materials["HW_" + look]
    if m.name not in o.data.materials:
        o.data.materials.append(m)
    return list(o.data.materials).index(m)


def panels(o, rules, base):
    """Cut o along planes so panel borders are clean lines, then colour each face by the first rule that holds."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    for planes, region, _ in rules:
        for p, n in planes:
            fl = list(bm.faces)
            hit = region(np.array([f.calc_center_median() for f in fl]), .03)
            geom = [f for f, k in zip(fl, hit) if k]
            geom = list({x for f in geom for x in (*f.verts, *f.edges, f)})
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=p, plane_no=n, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bm.to_mesh(o.data)
    bm.free()
    c = np.array([p.center for p in o.data.polygons])
    look = np.full(len(c), mat_index(o, base))
    for _, region, l in reversed(rules):
        look = np.where(region(c, 0.0), mat_index(o, l), look)
    o.data.polygons.foreach_set("material_index", look.astype(np.int32))
    o.data.polygons.foreach_set("use_smooth", [True] * len(c))


def band(f, s, a, b, bones, look, cond=lambda c: np.ones(len(c), bool)):
    """A ring round a limb between a and b along it."""
    A, B = BONES[bones[0] + "_" + s][0], BONES[bones[1] + "_" + s][0]
    d = (B - A)
    n = d.normalized()

    def region(c, pad):
        t, r = f(c, s)
        pad /= d.length
        return on(c, s) & (t > a - pad) & (t < b + pad) & (r < .16) & cond(c)
    return ([(A + d * a, n), (A + d * b, n)], region, look)


out_arm = lambda c: np.abs(c[:, 0]) > .205
low_leg = lambda c: c[:, 2] < .92
rules = []
for s in "lr":
    sg = 1 if s == "l" else -1
    if EVA:
        rules += [band(arm_t, s, .47, .57, ("upperarm", "lowerarm"), "FabricAccent", out_arm), band(thigh_t, s, .50, .57, ("thigh", "calf"), "FabricAccent", low_leg),
                  band(arm_t, s, .56, 1.24, ("upperarm", "lowerarm"), "FabricGrey", lambda c: np.zeros(len(c), bool))]
    else:
        rules += [band(arm_t, s, .30, .36, ("upperarm", "lowerarm"), "FabricAccent", out_arm), band(arm_t, s, .62, 1.22, ("upperarm", "lowerarm"), "FabricGrey", out_arm),
                  band(thigh_t, s, .80, 1.13, ("thigh", "calf"), "FabricGrey", low_leg), band(thigh_t, s, .50, .53, ("thigh", "calf"), "FabricAccent", low_leg)]
        # dark side panels from armpit to hip, and the inner thigh
        rules.append(([((sg * .118, 0, 0), (1, 0, 0)), ((0, 0, 1.27), (0, 0, 1)), ((sg * .200, 0, 0), (1, 0, 0))],
                      lambda c, pad, sg=sg: (c[:, 0] * sg > .118 - pad) & (c[:, 2] < 1.27 + pad) & (np.abs(c[:, 0]) < .200 + pad) & ((c[:, 2] > .80) | (c[:, 0] * sg > .118)), "FabricGrey"))
if not EVA:  # shoulder yoke
    rules.append(([((0, 0, 1.352), (0, 0, 1)), ((0, 0, 1.364), (0, 0, 1)), ((.24, 0, 0), (1, 0, 0)), ((-.24, 0, 0), (1, 0, 0))], lambda c, pad: (c[:, 2] > 1.352 - pad) & (c[:, 2] < 1.364 + pad) & (np.abs(c[:, 0]) < .24 + pad), "FabricAccent"))
    rules.append(([], lambda c, pad: (c[:, 2] >= 1.364) & (np.abs(c[:, 0]) < .24), "FabricGrey"))
else:
    rules.append(([((0, 0, 1.13), (0, 0, 1)), ((.19, 0, 0), (1, 0, 0)), ((-.19, 0, 0), (1, 0, 0))], lambda c, pad: (c[:, 2] > 1.13 - pad) & (np.abs(c[:, 0]) < .19 + pad), "Shell"))
panels(suit, rules, "FabricWhite")


def piping(o, r):
    """Raised seams along the panel borders."""
    m = o.data
    ef = {}
    for p in m.polygons:
        for k in p.edge_keys:
            ef.setdefault(k, []).append(p.material_index)
    edges = [k for k, v in ef.items() if len(v) == 2 and v[0] != v[1]]
    used = sorted({v for e in edges for v in e})
    ix = {v: i for i, v in enumerate(used)}
    pm = bpy.data.meshes.new("piping")
    pm.from_pydata([m.vertices[v].co + m.vertices[v].normal * r * .4 for v in used], [(ix[a], ix[b]) for a, b in edges], [])
    po = bpy.data.objects.new("piping", pm)
    sc.collection.objects.link(po)
    bpy.ops.object.select_all(action="DESELECT")
    po.select_set(True)
    bpy.context.view_layer.objects.active = po
    bpy.ops.object.convert(target="CURVE")
    po.data.bevel_depth, po.data.bevel_resolution = r, 1
    bpy.ops.object.convert(target="MESH")
    po.data.materials.clear()
    mat_index(po, "FabricDark" if EVA else "FabricGrey")
    parts.append(po)


piping(suit, .0016)

mark("panels")
# ------------------------------------------------------------------ gloves and boots
glove = shell(lambda c: np.full(len(c), .0045 if EVA else .0022), .0034, 5)
c = coords(glove)
W, H, F, D = nearest(c, 3)
cut = np.zeros(len(c), bool)
for s in "lr":
    t, _ = fore_t(c, s)
    cut |= on(c, s) & (t > WRIST - .06) & (np.abs(c[:, 0]) > .36)
keep(glove, cut)
bpy.context.view_layer.objects.active = glove
md = glove.modifiers.new('d', 'DECIMATE')
md.ratio = .45
bpy.ops.object.modifier_apply(modifier='d')


panels(glove, [], "FabricWhite" if EVA else "FabricGrey")
gc = coords(glove)
gn = np.array([p.normal for p in glove.data.polygons])
gp = np.array([p.center for p in glove.data.polygons])
gW, *_ = nearest(gp, 2)
grip = gW[:, col("fingers_l", "fingers_r", "tips_l", "tips_r", "thumb_l", "thumb_r")].sum(1) > .55
rub = mat_index(glove, "Rubber")
mi = np.array([p.material_index for p in glove.data.polygons])
mi[grip] = rub
glove.data.polygons.foreach_set("material_index", mi.astype(np.int32))
parts.append(glove)

boot = shell(lambda c: np.where(c[:, 2] < .10, .013, .026 if EVA else .019) + (.004 if EVA else 0), .0066, 26)
c = coords(boot)
t = np.maximum(np.where(on(c, "l"), calf_t(c, "l")[0], -1), np.where(on(c, "r"), calf_t(c, "r")[0], -1))
keep(boot, (t > ANKLE - .06) & (c[:, 2] < .45))
c = coords(boot)
c[:, 2] = np.where(c[:, 2] < .012, SOLE + (c[:, 2] - c[:, 2].min()) * .12, c[:, 2])   # flat sole
boot.data.vertices.foreach_set("co", c.ravel())
panels(boot, [([((0, 0, .006), (0, 0, 1))], lambda c, pad: c[:, 2] < .006 + pad, "Rubber"), ([((0, 0, .055), (0, 0, 1))], lambda c, pad: c[:, 2] < .055 + pad, "FabricGrey")], "FabricWhite" if EVA else "FabricGrey")
piping(boot, .0022)
parts.append(boot)

mark("gloves, boots")
# ------------------------------------------------------------------ hardware, each piece on one bone
rigid = []


def hard(name, bone, fn, sharp=35):
    k = hs.Kit(name, 3)
    fn(k)
    o = k.build(sharp_deg=sharp, ao=False, merge=.00005)
    o["bone"] = bone
    rigid.append(o)
    return o


def ring(k, centre, axis, r, w, h, look, seg=64):
    """A machined ring with chamfers and a groove."""
    k.lathe([(-w / 2, r - h), (-w / 2, r), (-w / 2 + h * .4, r + h * .5), (-w * .08, r + h * .5), (-w * .06, r + h * .25), (w * .06, r + h * .25), (w * .08, r + h * .5),
             (w / 2 - h * .4, r + h * .5), (w / 2, r), (w / 2, r - h)], look, seg, centre, hs.frame_to(axis))


def section(o, centre, axis, reach, half=.010, bins=72):
    """The outline of mesh o where the plane (centre, axis) cuts it: radius by angle about its middle."""
    ax = np.array(axis)
    F_ = hs.frame_to(axis)
    e1 = np.array(axis.orthogonal().normalized())
    e2 = np.cross(ax, e1)
    q = coords(o) - np.array(centre)
    h_ = q @ ax
    q = q[np.abs(h_) < half]
    p2 = np.stack([q @ e1, q @ e2], 1)
    p2 = p2[np.linalg.norm(p2, axis=1) < reach]
    mid = (p2.max(0) + p2.min(0)) / 2
    p2 = p2 - mid
    a_, r_ = np.arctan2(p2[:, 1], p2[:, 0]), np.linalg.norm(p2, axis=1)
    R = np.full(bins, np.nan)
    k_ = ((a_ + math.pi) / (2 * math.pi) * bins).astype(int) % bins
    for i in range(bins):
        if (k_ == i).any():
            R[i] = r_[k_ == i].max()
    ok = ~np.isnan(R)
    R = np.interp(np.arange(bins), np.arange(bins)[ok], R[ok], period=bins)
    for _ in range(6):
        R = (R * 2 + np.roll(R, 1) + np.roll(R, -1)) / 4
    return e1, e2, ax, mid, R


def hoop(name, bone, src, centre, axis, w, h, look, reach, grow=.0):
    """A ring that follows the outline of src there."""
    e1, e2, ax, mid, R = section(src, centre, axis, reach)
    base_r = 1.0
    o = hard(name, bone, lambda k: ring(k, Vector(), Vector((0, 0, 1)), base_r, w, h, look, 72))
    v = coords(o)
    a_ = np.arctan2(v[:, 1], v[:, 0])
    extra = np.linalg.norm(v[:, :2], axis=1) - base_r
    rr = np.interp((a_ + math.pi) / (2 * math.pi) * len(R), np.arange(len(R)) + .5, R, period=len(R)) + extra + grow
    out_ = np.array(centre) + np.outer(mid[0] + rr * np.cos(a_), e1) + np.outer(mid[1] + rr * np.sin(a_), e2) + np.outer(v[:, 2], ax)
    o.data.vertices.foreach_set("co", out_.ravel())
    return o


for s in "lr":
    for a_, b_, t_, bone, look, w in (("lowerarm", "hand", WRIST - .035, "lowerarm", "Metal", .030), ("calf", "foot", ANKLE - .03, "calf", "Metal" if EVA else "FabricDark", .026)):
        A, B = BONES[a_ + "_" + s][0], BONES[b_ + "_" + s][0]
        hoop("ring", bone + "_" + s, suit, A.lerp(B, t_), (B - A).normalized(), w, .006, look, .115)
    if EVA:  # shoulder bearing
        A, B = BONES["upperarm_" + s][0], BONES["lowerarm_" + s][0]
        hoop("bearing", "upperarm_" + s, suit, A.lerp(B, .37), (B - A).normalized(), .024, .007, "Metal", .105)
    else:    # boot straps
        A, B = BONES["calf_" + s][0], BONES["foot_" + s][0]
        for t_ in (.74, .90):
            hoop("strap", "calf_" + s, boot, A.lerp(B, t_), (B - A).normalized(), .020, .0030, "FabricDark", .105)

NECK = Vector((0, .000, 1.437))
HC = Vector((0, -.010, 1.612))                       # helmet centre
RX, RY, RZ = (.170, .186, .182) if EVA else (.158, .176, .172)
hard("collar", "chest", lambda k: (ring(k, NECK, Vector((0, -.10, 1)), .128, .030, .010, "Metal", 96), ring(k, NECK + Vector((0, 0, -.022)), Vector((0, -.10, 1)), .134, .018, .012, "ShellGrey" if EVA else "FabricDark", 96),
                                   k.lathe([(-.050, .148), (-.040, .150), (-.028, .146), (-.020, .132)], "Shell", 96, NECK, hs.frame_to(Vector((0, -.10, 1)))) if EVA else None))


def dome(name, look, inside, grow, nu=120, nv=76, solid=.004):
    """Part of the helmet ellipsoid: the faces whose direction passes inside(d), edges pulled onto the border."""
    vs, ds = [], []
    for j in range(nv + 1):
        th = math.pi * (.02 + .80 * j / nv)
        for i in range(nu):
            ph = 2 * math.pi * i / nu
            ds.append((math.sin(th) * math.sin(ph), -math.sin(th) * math.cos(ph), math.cos(th)))
    ds = np.array(ds)
    val = inside(ds)
    fs = [(j * nu + i, (j + 1) * nu + i, (j + 1) * nu + (i + 1) % nu, j * nu + (i + 1) % nu) for j in range(nv) for i in range(nu)]
    fs = [f for f in fs if val[list(f)].mean() > 0]
    rim = {}
    for f in fs:
        for a, b in zip(f, f[1:] + f[:1]):
            k = tuple(sorted((a, b)))
            rim[k] = rim.get(k, 0) + 1
    for v in {v for k, n_ in rim.items() if n_ == 1 for v in k}:
        d = ds[v].copy()
        for _ in range(12):  # Newton steps to inside(d) = 0
            f0 = inside(d[None])[0]
            g = np.array([(inside((d + e)[None])[0] - f0) / 1e-4 for e in np.eye(3) * 1e-4])
            g -= d * (g @ d)
            d = d - g * np.clip(f0 / max(g @ g, 1e-6), -.2, .2)
            d /= np.linalg.norm(d)
        ds[v] = d
    vs = np.array(HC) + ds * (np.array([RX, RY, RZ]) + grow)
    m = bpy.data.meshes.new(name)
    m.from_pydata([tuple(v) for v in vs], [], fs)
    o = bpy.data.objects.new(name, m)
    sc.collection.objects.link(o)
    mat_index(o, look)
    bm = bmesh.new()
    bm.from_mesh(m)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(m)
    bm.free()
    m.polygons.foreach_set("use_smooth", [True] * len(m.polygons))
    bpy.context.view_layer.objects.active = o
    if solid:
        md = o.modifiers.new("s", "SOLIDIFY")
        md.thickness, md.offset = solid, 1
        bpy.ops.object.modifier_apply(modifier="s")
        md = o.modifiers.new("b", "BEVEL")
        md.width, md.segments, md.limit_method = solid * .3, 2, "ANGLE"
        bpy.ops.object.modifier_apply(modifier="b")
    o["bone"] = "chest"
    rigid.append(o)
    return o


FLOOR = lambda d: d[:, 2] + .93                      # open below: the neck
face = lambda w, up, down, back: (lambda d: np.minimum(1 - np.sqrt((d[:, 0] / w) ** 2 + ((d[:, 2] - (up - down) / 2) / ((up + down) / 2)) ** 2), back - d[:, 1]))
opening = face(.93, .62, .70, .05) if not EVA else face(.90, .55, .62, .05)
dome("Bubble", "Glass", lambda d: np.minimum(face(.97, .68, .76, .12)(d), FLOOR(d)), -.004, solid=0)
dome("Helmet", "Shell", lambda d: np.minimum(-opening(d), FLOOR(d)), .002, solid=.007)
rimw = .055
dome("Rim", "ShellBlack" if not EVA else "ShellGrey", lambda d: np.minimum(opening(d) + rimw, -opening(d) + .004), .008, solid=.004)
if EVA:
    dome("Visor", "Visor", lambda d: np.minimum(face(.92, .56, .30, .04)(d), 9), .012, solid=.003)
    dome("Brow", "Shell", lambda d: np.minimum(-face(.97, .60, .75, .10)(d), d[:, 2] - .30), .016, solid=.006)
for sg in (-1, 1):
    def side(k, sg=sg):
        P = HC + Vector((sg * (RX + .008), .012, .0))
        k.lathe([(0, .034), (.010, .034), (.013, .030), (.013, .012), (.010, .010)], "ShellGrey" if not EVA else "Metal", 40, P, hs.frame_to(Vector((sg, 0, 0))))
        if EVA:  # helmet lights and camera
            Q = HC + Vector((sg * (RX + .020), -.050, .105))
            k.box(Q, (.040, .085, .040), "Shell", bevel=.008)
            for dz in (-.0095, .0095):
                k.lathe([(0, .0085), (.004, .0095), (.005, .0085), (.003, .0075), (.003, .0001)], "Window", 24, Q + Vector((0, -.0425, dz)), hs.frame_to(Vector((0, -1, 0))))
    hard("side", "chest", side)

if EVA:
    def pack(k):
        c_ = Vector((0, .262, 1.215))
        k.box(c_, (.50, .205, .66), "Shell", bevel=.035)
        k.box(c_ + Vector((0, .010, .385)), (.40, .16, .13), "Shell", bevel=.03)
        k.box(c_ + Vector((0, -.004, -.385)), (.44, .17, .12), "ShellGrey", bevel=.02)
        S = hs.flat(c_ + Vector((0, .1025, 0)), (-1, 0, 0), (0, 0, 1))
        for u0, u1, v0, v1 in ((-.20, .20, .06, .27), (-.20, -.01, -.27, .04), (.01, .20, -.27, .04)):
            k.slab(S, u0, u1, v0, v1, .008, "Shell", .004, tint=.8)
            for u in (u0 + .012, u1 - .012):
                for v in (v0 + .012, v1 - .012):
                    k.lathe([(0, .004), (.0025, .004), (.0025, .0001)], "Metal", 10, S(u, v, .008), hs.frame_to(Vector((0, 1, 0))))
        k.text("ODYSSEY", S(0, .165, .009), (-1, 0, 0), (0, 0, 1), .052, "ShellBlack", raise_m=.0012)
        for x in (-.10, .10):
            k.slab(S, x - .06, x + .06, -.20, -.10, .013, "ShellGrey", .004)
            for q in range(5):
                k.slab(S, x - .05, x + .05, -.192 + q * .018, -.184 + q * .018, .0155, "ShellBlack", .001)
        for sg in (-1, 1):  # jet blocks, handrails, life-support hoses to the chest unit
            k.box(c_ + Vector((sg * .262, .02, .24)), (.035, .06, .06), "Metal", bevel=.006)
            for d in ((sg, 0, 0), (0, 1, 0), (0, 0, 1)):
                k.lathe([(0, .006), (.012, .011), (.012, .009), (.002, .004)], "Dark", 16, c_ + Vector((sg * .262, .02, .24)) + Vector(d) * .03, hs.frame_to(Vector(d)))
            k.pipe([c_ + Vector((sg * .258, -.03, -.20)), c_ + Vector((sg * .285, -.03, -.20)), c_ + Vector((sg * .285, -.03, .10)), c_ + Vector((sg * .258, -.03, .10))], .007, "Metal", 10)
            a_, b_ = Vector((sg * .175, .16, 1.06)), Vector((sg * .080, -.222, 1.165))
            pts = [a_, Vector((sg * .235, .06, 1.04)), Vector((sg * .245, -.06, 1.05)), Vector((sg * .205, -.17, 1.09)), Vector((sg * .13, -.235, 1.135)), b_]
            fine = []
            for i in range(41):  # Catmull-Rom
                t_ = i / 40 * (len(pts) - 1)
                j = min(int(t_), len(pts) - 2)
                u = t_ - j
                p0, p1, p2, p3 = pts[max(j - 1, 0)], pts[j], pts[j + 1], pts[min(j + 2, len(pts) - 1)]
                fine.append(.5 * ((2 * p1) + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3))
            k.pipe(fine, .0125, "FabricGrey" if sg < 0 else "FabricWhite", 14)

        # chest unit
        m_ = Vector((0, -.222, 1.215))
        k.box(m_, (.25, .085, .155), "Shell", bevel=.014)
        S = hs.flat(m_ + Vector((0, -.0425, 0)), (1, 0, 0), (0, 0, 1))
        k.slab(S, -.105, .015, .005, .062, .004, "ShellBlack", .002)
        k.slab(S, -.098, .008, .012, .055, .0055, "Window", .001, tint=.25)
        for i in range(3):
            k.lathe([(0, .012), (.012, .010), (.014, .008), (.014, .0001)], "ShellGrey" if i else "ShellOrange", 20, S(.042 + .028 * i, .034, 0), hs.frame_to(Vector((0, -1, 0))))
        for i in range(6):
            k.box(S(-.095 + .036 * i, -.030, .004), (.020, .010, .012), ("ShellGrey", "Red", "ShellGrey")[i % 3], bevel=.002)
        for x in (-.080, .080):
            k.lathe([(-.01, .020), (.02, .020), (.022, .017), (.022, .0001)], "Metal", 28, m_ + Vector((x, -.018, -.0775)) + Vector((0, 0, .012)), hs.frame_to(Vector((0, 0, -1))))
        # hard torso's lower ring
    hard("pack", "chest", pack)
    hoop("waist", "spine2", suit, Vector((0, 0, 1.120)), Vector((0, 0, 1)), .034, .012, "Metal", .24, .002)
else:
    from mathutils.bvhtree import BVHTree
    bvh = BVHTree.FromObject(suit, bpy.context.evaluated_depsgraph_get())

    def onto(x, z, front=True):
        h_ = bvh.ray_cast(Vector((x, -.6 if front else .6, z)), Vector((0, 1 if front else -1, 0)))
        return h_[0], h_[1]

    def zipper(k):
        pts = [onto(.0 + .0 * i, 1.395 - i * .0125)[0] for i in range(37)]
        pts = [p + Vector((0, -.0015, 0)) for p in pts if p]
        k.pipe(pts, .0042, "FabricDark", 8)
        k.pipe([p + Vector((0, -.0035, 0)) for p in pts], .0018, "Metal", 6)
        p, n = onto(.0, 1.375)
        k.box(p + Vector((0, -.008, 0)), (.009, .005, .022), "Metal", bevel=.0015)
    hard("zip", "spine2", zipper)

    def ports(k):  # umbilical connectors
        for x, z, look in ((.075, 1.125, "FabricAccent"), (-.075, 1.125, "Metal"), (.082, 1.055, "Metal")):
            p, n = onto(x, z)
            k.lathe([(-.008, .026), (.004, .026), (.006, .023), (.006, .019), (.018, .019), (.020, .017), (.020, .012), (.012, .010), (.012, .0001)], "Metal", 32, p, hs.frame_to(n))
            k.lathe([(.019, .0168), (.0215, .0168), (.0215, .0125), (.019, .0125)], look, 32, p, hs.frame_to(n))
        p, n = onto(-.085, 1.285)
        up = (Vector((0, 0, 1)) - n * n.z).normalized()
        rt = up.cross(n)
        S = hs.flat(p, rt, up)
        k.slab(S, -.048, .048, -.013, .013, .003, "FabricDark", .001, base=-.004)
        k.text("ODYSSEY", S(0, 0, .0032), rt, up, .0125, "FabricWhite", raise_m=.0008)
        p, n = onto(.085, 1.285)                       # mission patch: a ring ship over a planet's limb
        up = (Vector((0, 0, 1)) - n * n.z).normalized()
        rt = up.cross(n)
        k.lathe([(-.006, .034), (.002, .034), (.003, .032), (.003, .0001)], "FabricDark", 48, p, hs.frame_to(n))
        k.lathe([(.003, .034), (.0042, .0335), (.0042, .0310), (.003, .0305)], "FabricAccent", 48, p, hs.frame_to(n))
        k.lathe([(.003, .017), (.0040, .0165), (.0040, .0125), (.003, .012)], "FabricWhite", 40, p + up * .003, hs.frame_to(n))
        k.box(p + up * .003 + n * .0036, (.050, .003, .0022), "FabricWhite", bevel=.0005)
    hard("ports", "spine2", ports)

    for sg, s in ((1, "l"), (-1, "r")):  # thigh pockets
        def pocket(k, sg=sg):
            for i in range(1):
                h_ = bvh.ray_cast(Vector((sg * .5, -.03, .70)), Vector((-sg, 0, 0)))
                p, n = h_[0], h_[1]
                up = (Vector((0, 0, 1)) - n * n.z).normalized()
                S = hs.flat(p, up.cross(n), up)
                k.slab(S, -.055, .055, -.085, .065, .016, "FabricWhite", .008, base=-.035)
                k.slab(S, -.058, .058, .040, .072, .020, "FabricGrey", .004, base=-.030)
        hard("pocket", "thigh_" + s, pocket)

mark("hardware")
# ------------------------------------------------------------------ UVs, weights, joining
FAB = .25   # metres per repeat of the weave


def cloth_uv(o):
    m = o.data
    while m.uv_layers:
        m.uv_layers.remove(m.uv_layers[0])
    uv = m.uv_layers.new(name="UVMap").data
    for p in m.polygons:
        n = p.normal
        a = max(range(3), key=lambda i: abs(n[i]))
        i, j = ((1, 2), (0, 2), (0, 1))[a]
        for li in p.loop_indices:
            q = m.vertices[m.loops[li].vertex_index].co
            uv[li].uv = (q[i] / FAB, q[j] / FAB)


def weigh(o, bone=None):
    for b in ORDER:
        o.vertex_groups.new(name=b)
    if bone:
        o.vertex_groups[bone].add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        return
    W, *_ = nearest(coords(o), 8)
    # smooth over the mesh: offset cloth is far from the skin, and steps between bones would show
    E = np.array([e.vertices for e in o.data.edges])
    if len(E):
        deg = np.bincount(E.ravel(), minlength=len(W)).astype(np.float32)[:, None]
        for _ in range(5):
            S_ = np.zeros_like(W)
            np.add.at(S_, E[:, 0], W[E[:, 1]])
            np.add.at(S_, E[:, 1], W[E[:, 0]])
            W = .5 * W + .5 * S_ / np.maximum(deg, 1)
    if EVA and o is not glove and o is not boot:  # the hard torso moves as one
        c_ = coords(o)
        k = (sm(1.10, 1.16, c_[:, 2]) * sm(.215, .18, np.abs(c_[:, 0])))[:, None]
        T = np.zeros_like(W)
        T[:, ORDER.index("chest")] = 1
        W = W * (1 - k) + T * k
    top = np.argsort(-W, 1)[:, :4]
    for i in range(len(W)):
        s_ = W[i, top[i]].sum()
        for b in top[i]:
            if W[i, b] > .01:
                o.vertex_groups[ORDER[b]].add([i], float(W[i, b] / s_), "REPLACE")


for o in parts:
    cloth_uv(o)
    weigh(o)
for o in rigid:
    if not o.data.uv_layers or o.data.uv_layers[0].name != "UVMap":
        cloth_uv(o)
    weigh(o, o["bone"])
bpy.data.objects.remove(skin)
bpy.ops.object.select_all(action="DESELECT")
for o in parts + rigid:
    o.select_set(True)
bpy.context.view_layer.objects.active = suit
bpy.ops.object.join()
suit.name = "SK_Suit_" + NAME
suit.data.set_sharp_from_angle(angle=math.radians(42))

mark("weights")
# occlusion in the vertex colour, as on the hulls (visor and glass hidden: they must not darken the inside)
for a in list(suit.data.color_attributes):
    suit.data.color_attributes.remove(a)
colr = suit.data.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
suit.data.color_attributes.active_color = colr
sc.render.engine, sc.cycles.samples = "CYCLES", 20
if not sc.world:
    sc.world = bpy.data.worlds.new("w")
sc.world.light_settings.distance = .22
sc.render.bake.target = "VERTEX_COLORS"
bpy.ops.object.bake(type="AO")
n = len(suit.data.loops)
c4 = np.empty(n * 4, np.float32)
colr = suit.data.color_attributes["Col"]
colr.data.foreach_get("color", c4)
c4 = c4.reshape(-1, 4)
c4[:, 1], c4[:, 2], c4[:, 3] = 0, .6, 1
colr.data.foreach_set("color", c4.ravel())

mark("occlusion")
# ------------------------------------------------------------------ rig
ad = bpy.data.armatures.new("Crew")
arm = bpy.data.objects.new("Crew", ad)
sc.collection.objects.link(arm)
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
for b, (h_, par) in BONES.items():
    e = ad.edit_bones.new(b)
    e.head, e.tail, e.roll = h_, h_ + Vector((0, 0, .08)), 0   # all aligned to the world: simple to animate
    if par:
        e.parent = ad.edit_bones[par]
bpy.ops.object.mode_set(mode="POSE")
suit.parent = arm
suit.modifiers.new("arm", "ARMATURE").object = arm
FPS = 30
sc.render.fps = FPS
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
for pb in arm.pose.bones:
    pb.rotation_mode = "QUATERNION"
REST = arm.pose.bones["root"].bone.matrix_local.to_3x3()


def rot(axis, deg):
    """Rotation about a world axis, in the bones' (shared) local axes."""
    return Quaternion(REST.inverted() @ axis, math.radians(deg))


def action(name, seconds, pose, step=3):
    act = bpy.data.actions.new(name)
    arm.animation_data_create()
    arm.animation_data.action = act
    n_ = int(round(seconds * FPS))
    for f in list(range(0, n_, step)) + [n_]:
        P = pose(2 * math.pi * f / n_)
        for pb in arm.pose.bones:
            q, t_ = Quaternion(), Vector()
            for item in P.get(pb.name, []):
                if isinstance(item, Vector):
                    t_ = REST.inverted() @ item
                else:
                    q = rot(*item) @ q
            pb.rotation_quaternion, pb.location = q, t_
            pb.keyframe_insert("rotation_quaternion", frame=f)
            if pb.name == "pelvis":
                pb.keyframe_insert("location", frame=f)
    tr = arm.animation_data.nla_tracks.new()
    tr.name = name
    tr.strips.new(name, 0, act)
    tr.mute = True
    arm.animation_data.action = None


def base(arms=24.0, elbow=14.0, curl=16.0):
    """Standing: arms from the A pose to the sides. +X rotation swings a hanging limb forward (-Y)... toward the front."""
    P = {}
    for s, sg in (("l", 1), ("r", -1)):
        P["upperarm_" + s] = [(Y, sg * arms)]
        P["lowerarm_" + s] = [(X, -elbow), (Y, sg * 16)]
        P["fingers_" + s], P["tips_" + s] = [(Y, sg * curl)], [(Y, sg * curl * 1.4)]
    return P


def idle(t):
    P = base(27 if not EVA else 13)
    b_, w_ = math.sin(t * 2), math.sin(t)
    P["pelvis"] = [Vector((.008 * w_, 0, -.002)), (Y, .5 * w_)]
    P["spine"], P["spine2"], P["chest"] = [(Y, -.8 * w_)], [(X, .5 * b_)], [(X, .5 * b_), (Z, 1.5 * w_)]
    P["head"] = [(Z, 7 * math.sin(t + .7)), (X, 1.5 * math.sin(t * 2 + 1))]
    for s, sg in (("l", 1), ("r", -1)):
        P["upperarm_" + s].append((X, .8 * b_))
        P["thigh_" + s], P["foot_" + s] = [(Y, -.5 * w_)], [(Y, .3 * w_)]
    return P


def walk(t):
    P = base(27 if not EVA else 13, 20)
    P["pelvis"] = [Vector((.016 * math.sin(t), 0, -.016 + .014 * math.cos(2 * t + .5))), (Z, 4 * math.sin(t))]
    P["spine2"], P["chest"], P["head"] = [(Z, -3 * math.sin(t))], [(Z, -4 * math.sin(t)), (X, -2)], [(Z, 3 * math.sin(t)), (X, 1)]
    for s, sg, ph in (("l", 1, 0), ("r", -1, math.pi)):
        a = t + ph
        P["thigh_" + s] = [(X, -(4 + 21 * math.sin(a)))]
        P["calf_" + s] = [(X, 7 + 44 * max(0, math.cos(a + .35)) ** 1.6 + 5 * max(0, -math.cos(a)))]
        P["foot_" + s] = [(X, -(6 * math.sin(a + 2.6)) - 4)]
        P["upperarm_" + s].append((X, 15 * math.sin(a)))
        P["lowerarm_" + s] = [(X, -(22 - 8 * math.sin(a))), (Y, sg * 14)]
    return P


def wave(t):
    P = idle(t)
    P["upperarm_r"] = [(Y, 52), (X, -14)]
    P["lowerarm_r"] = [(Y, 62 + 13 * math.sin(4 * t)), (X, -12)]
    P["hand_r"] = [(Y, 8 * math.sin(4 * t - .6))]
    P["fingers_r"], P["tips_r"] = [(Y, -3)], [(Y, -2)]
    return P


def drift(t):
    """Weightless: the neutral body posture, arms floating up, knees and hips bent."""
    P = {"pelvis": [Vector((0, 0, 0))]}
    w_, v_ = math.sin(t), math.sin(t + 1.4)
    P["spine"], P["chest"], P["head"] = [(X, 5 + w_)], [(X, 4 + v_), (Z, 4 * v_)], [(Z, 12 * math.sin(t - .5)), (X, -3)]
    for s, sg, k in (("l", 1, 1), ("r", -1, .7)):
        P["thigh_" + s] = [(X, -(26 * k + 3 * v_)), (Y, -sg * 5)]
        P["calf_" + s] = [(X, 42 * k + 4 * w_)]
        P["foot_" + s] = [(X, 24)]
        P["upperarm_" + s] = [(Y, sg * (6 + 2 * v_)), (X, -(38 + 6 * (w_ if s == "l" else v_)))]
        P["lowerarm_" + s] = [(X, -(38 + 7 * (v_ if s == "l" else w_)))]
        P["fingers_" + s], P["tips_" + s] = [(Y, sg * 22)], [(Y, sg * 26)]
    return P


ACTIONS = {"Idle": (6.0, idle), "Walk": (1.12, walk), "Wave": (4.0, wave), "Drift": (9.0, drift)}
for n_, (sec, fn) in ACTIONS.items():
    action(n_, sec, fn, 2 if n_ == "Walk" else 4)
bpy.ops.object.mode_set(mode="OBJECT")

mark("animation")
mats = list(suit.data.materials)
for i, m in enumerate(mats):
    k = "SLOT_" + m.name
    suit.data.materials[i] = bpy.data.materials.get(k) or bpy.data.materials.new(k)
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
suit.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "Suit_%s.glb" % NAME), use_selection=True, export_yup=True, export_animations=True, export_animation_mode="NLA_TRACKS",
                          export_force_sampling=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_def_bones=False)
for i, m in enumerate(mats):
    suit.data.materials[i] = m
print("[crew] Suit_%s: %d triangles, slots %s" % (NAME, sum(len(p.vertices) - 2 for p in suit.data.polygons), [m.name[3:] for m in mats]))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "Suit_%s.blend" % NAME))
