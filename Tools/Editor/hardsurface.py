# Hard-surface modelling kit for the vehicles (Blender Python, headless): plated hulls with real
# raised, bevelled panels and machinery between them, trusses, pipes, tanks, nozzles, lettering.
# Used by build_odyssey.py and build_rocket.py. See CLAUDE.md "Vehicles".
#
# Material slots are named HW_<Look>; import_vehicles.py assigns the game's MI_HW_<Look> to them
# (textures from build_hardware_textures.py, 1 UV unit = TILE metres). Vertex colour:
#   R ambient occlusion (baked with Cycles), G free, B per-panel tint 0..1.
import bmesh
import bpy
import math
import os
import random
from mathutils import Matrix, Vector

TILE = 5.0  # metres per texture repeat
REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
TEX = os.path.join(REPO, "SourceArt", "Textures", "Hardware")
PREVIEW = os.path.join(REPO, "Saved", "VehicleBuild")
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

# look -> (texture set, tint, metallic scale, roughness scale) : previews here, MI_HW_* in the game
LOOKS = {
    "White": ("Paint", (0.80, 0.80, 0.79)), "Grey": ("Paint", (0.36, 0.37, 0.39)), "Orange": ("Paint", (0.80, 0.24, 0.04)),
    "Black": ("Paint", (0.035, 0.036, 0.04)), "Dark": ("Metal", (0.13, 0.135, 0.145)), "Metal": ("Metal", (0.55, 0.55, 0.56)),
    "Copper": ("Metal", (0.62, 0.36, 0.22)), "Foil": ("Foil", (0.95, 0.66, 0.26)), "Radiator": ("Radiator", (0.10, 0.10, 0.11)),
    "Shell": ("Clean", (0.82, 0.82, 0.81)), "ShellGrey": ("Clean", (0.42, 0.43, 0.45)), "ShellBlack": ("Clean", (0.03, 0.031, 0.034)),
    "ShellOrange": ("Clean", (0.80, 0.22, 0.03)), "Concrete": ("Clean", (0.40, 0.385, 0.355)), "Red": ("Paint", (0.42, 0.07, 0.04)), "Leaf": ("Ground", (0.62, 0.72, 0.5)),
    "Ground": ("Ground", (0.9, 0.9, 0.9)), "Sand": ("Clean", (0.62, 0.53, 0.38)),
    "FabricWhite": ("Fabric", (0.80, 0.79, 0.76)), "FabricGrey": ("Fabric", (0.24, 0.25, 0.275)), "FabricDark": ("Fabric", (0.055, 0.056, 0.062)),
    "FabricAccent": ("Fabric", (0.80, 0.22, 0.03)), "Rubber": ("Fabric", (0.035, 0.035, 0.038)),
    "Window": (None, (1.0, 0.8, 0.55)), "Hot": ("Metal", (0.25, 0.24, 0.24)),
}


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for name, (tex, tint) in LOOKS.items():
        m = bpy.data.materials.new("HW_" + name)
        m.use_nodes = True
        nt, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*tint, 1)
        if not tex:
            b.inputs["Emission Color"].default_value = (*tint, 1)
            b.inputs["Emission Strength"].default_value = 3.0
            continue

        def image(suffix, data):
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.load(os.path.join(TEX, "T_HW_%s_%s.png" % (tex, suffix)), check_existing=True)
            if data:
                n.image.colorspace_settings.name = "Non-Color"
            return n
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(image("D", False).outputs["Color"], mix.inputs[6])
        mix.inputs[7].default_value = (*tint, 1)
        nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(image("M", True).outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Red"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Green"], b.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(image("N", True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])


# ------------------------------------------------------------------ surfaces: (u, v, h) in metres

def flat(origin, u, v):
    """Plane through origin spanned by unit vectors u, v; h rises along u x v."""
    o, u, v = Vector(origin), Vector(u).normalized(), Vector(v).normalized()
    n = u.cross(v).normalized()
    return lambda a, b, h=0.0: o + u * a + v * b + n * h


def tube(x0, r0, x1, r1, centre=Vector(), axis=None):
    """Cylinder / cone about local X. u runs round (metres at the mean radius), v along from x0 to x1."""
    rm, length = 0.5 * (r0 + r1), math.hypot(x1 - x0, r1 - r0)
    sl, cl = (r1 - r0) / length, (x1 - x0) / length
    m = axis or Matrix.Identity(3)
    c = Vector(centre)

    def s(u, v, h=0.0):
        a, t = -u / rm, v / length  # u x v points outward
        r = r0 + (r1 - r0) * t + h * cl
        return c + m @ Vector((x0 + (x1 - x0) * t - h * sl, r * math.sin(a), r * math.cos(a)))
    s.round = 2 * math.pi * rm
    s.length = length
    s.step = rm * 2 * math.pi / max(24, min(96, int(14 + rm * 4)))
    return s


def frame_to(d, up=None):
    """Rotation taking local X to d."""
    d = Vector(d).normalized()
    y = (Vector(up) if up else (Z if abs(d.z) < 0.9 else X)).cross(d).normalized()
    return Matrix((d, y, d.cross(y))).transposed()


class Kit:
    def __init__(self, name, seed=1):
        self.name, self.rng = name, random.Random(seed)
        self.v, self.f, self.uv, self.m, self.c = [], [], [], [], []
        self.mats = []

    # ---- raw
    def face(self, pts, uvs, mat, tint=0.5):
        i = len(self.v)
        self.v.extend(tuple(p) for p in pts)
        self.f.append(tuple(range(i, i + len(pts))))
        self.uv.extend(uvs)
        if mat not in self.mats:
            self.mats.append(mat)
        self.m.append(self.mats.index(mat))
        self.c.append(tint)

    def strip(self, rows, uvs, mat, tint=0.5, closed=False):
        """Grid of quads through rows of points (shared vertices are merged at build)."""
        for j in range(len(rows) - 1):
            n = len(rows[j])
            for k in range(n if closed else n - 1):
                q = (k + 1) % n
                ua, ub = uvs[j][k], uvs[j][q]
                va, vb = uvs[j + 1][k], uvs[j + 1][q]
                if closed and q == 0:
                    step = (uvs[j][1][0] - uvs[j][0][0])
                    ub, vb = (ua[0] + step, ub[1]), (va[0] + step, vb[1])
                self.face((rows[j][k], rows[j][q], rows[j + 1][q], rows[j + 1][k]), (ua, ub, vb, va), mat, tint)

    # ---- plates
    def slab(self, S, u0, u1, v0, v1, h, mat, bevel=0.05, base=0.0, tint=None):
        """A plate standing h proud of the surface, edges chamfered so they catch the light."""
        w, l = u1 - u0, v1 - v0
        if w < 0.02 or l < 0.02:
            return
        tint = self.rng.random() if tint is None else tint
        b = min(bevel, 0.3 * w, 0.3 * l, 0.8 * abs(h - base) if h != base else bevel)
        n = max(1, int(math.ceil(w / getattr(S, "step", 1e9))))
        ou, ov = self.rng.random() * 7, self.rng.random() * 7  # every plate its own piece of texture
        T = TILE

        def ring(inset, height):
            a0, a1, b0, b1 = u0 + inset, u1 - inset, v0 + inset, v1 - inset
            us = [a0 + (a1 - a0) * i / n for i in range(n + 1)]
            return [(u, b0) for u in us] + [(u, b1) for u in reversed(us)], height
        prev = None
        for inset, height in ((0.0, base), (0.0, h - b if h > base else h + b), (b, h)):
            pts, hh = ring(inset, height)
            P = [S(u, v, hh) for u, v in pts]
            if prev:
                m = len(P)
                for k in range(m):
                    q = (k + 1) % m
                    (pu, pv), (qu, qv) = pts[k], pts[q]
                    self.face((prev[0][k], prev[0][q], P[q], P[k]),
                              (((prev[1][k][0]) / T + ou, prev[1][k][1] / T + ov), (prev[1][q][0] / T + ou, prev[1][q][1] / T + ov),
                               ((qu + abs(hh)) / T + ou, (qv + abs(hh)) / T + ov), ((pu + abs(hh)) / T + ou, (pv + abs(hh)) / T + ov)), mat, tint)
            prev = (P, pts)
        P, pts = prev
        for k in range(n):
            q = 2 * n + 1 - k
            idx = (k, k + 1, q - 1, q)
            self.face([P[i] for i in idx], [(pts[i][0] / T + ou, pts[i][1] / T + ov) for i in idx], mat, tint)

    def split(self, u0, u1, v0, v1, size):
        """Irregular rectangles between 0.45 and 1 x size (or longer strips)."""
        out, todo = [], [(u0, u1, v0, v1)]
        while todo:
            a, b, c, d = todo.pop()
            w, l = b - a, d - c
            lim = size * self.rng.uniform(0.6, 1.25)
            if max(w, l) <= lim or max(w, l) < 0.3:
                out.append((a, b, c, d))
            elif w >= l:
                s = a + w * self.rng.choice((0.5, 0.5, 0.33, 0.67, 0.4, 0.6))
                todo += [(a, s, c, d), (s, b, c, d)]
            else:
                s = c + l * self.rng.choice((0.5, 0.5, 0.33, 0.67, 0.4, 0.6))
                todo += [(a, b, c, s), (a, b, s, d)]
        return out

    def plate(self, S, u0, u1, v0, v1, size=6.0, mats=(("White", 1.0),), height=(0.08, 0.3), gap=0.06, detail=0.15, under="Dark", bevel=0.05):
        """Covers a patch with plates over a dark under-skin; `detail` of them become machinery bays."""
        if under:
            n = max(1, int(math.ceil((u1 - u0) / getattr(S, "step", 1e9))))
            us = [u0 + (u1 - u0) * i / n for i in range(n + 1)]
            self.strip([[S(u, v0) for u in us], [S(u, v1) for u in us]], [[(u / TILE, v0 / TILE) for u in us], [(u / TILE, v1 / TILE) for u in us]], under, 0.3)
        names, weights = [m for m, _ in mats], [w for _, w in mats]
        for a, b, c, d in self.split(u0, u1, v0, v1, size):
            if self.rng.random() < detail and min(b - a, d - c) > 0.8:
                self.bay(S, a + gap, b - gap, c + gap, d - gap, height[1])
                continue
            mat = self.rng.choices(names, weights)[0]
            h = self.rng.uniform(*height)
            self.slab(S, a + gap / 2, b - gap / 2, c + gap / 2, d - gap / 2, h, mat, bevel)
            w, l = b - a, d - c
            r = self.rng.random()
            if min(w, l) > 1.6 and r < 0.30:   # a second, smaller layer on top
                i = min(w, l) * self.rng.uniform(0.12, 0.25)
                self.slab(S, a + i, b - i, c + i, d - i, h + self.rng.uniform(0.04, 0.12), mat, bevel, base=h - 0.01)
            elif min(w, l) > 1.2 and r < 0.42:  # a hatch or box near a corner
                s = min(w, l) * 0.2
                uu, vv = a + s + self.rng.random() * (w - 3 * s), c + s + self.rng.random() * (l - 3 * s)
                self.slab(S, uu, uu + s, vv, vv + s * self.rng.uniform(1, 2), h + 0.12, self.rng.choice(("Grey", "Dark", mat)), 0.03, base=h - 0.01)

    def bay(self, S, u0, u1, v0, v1, top):
        """Exposed machinery: louvres, pipe runs, boxes and cans down in a recess."""
        w, l = u1 - u0, v1 - v0
        kind = self.rng.random()
        if kind < 0.3:     # louvres
            n = max(3, int(l / 0.35))
            for i in range(n):
                a = v0 + l * (i + 0.15) / n
                self.slab(S, u0 + 0.05 * w, u1 - 0.05 * w, a, a + l / n * 0.55, top * 0.9, "Metal" if i % 7 == 3 else "Dark", 0.02, tint=0.5)
        elif kind < 0.6:   # pipe runs
            n = max(2, int(w / 0.45))
            for i in range(n):
                r = min(0.16, 0.36 * w / n)
                u = u0 + w * (i + 0.5) / n
                self.pipe([S(u, v0, r + 0.02), S(u, v1, r + 0.02)], r, self.rng.choice(("Metal", "Dark", "Copper", "Grey")), 7)
            for t in (0.2, 0.75):
                self.slab(S, u0, u1, v0 + l * t, v0 + l * t + 0.16, top + 0.18, "Dark", 0.02)
        else:              # boxes and cans
            for a, b, c, d in self.split(u0, u1, v0, v1, max(0.7, min(w, l) * 0.5)):
                i = 0.08
                if self.rng.random() < 0.25 and min(b - a, d - c) > 0.5:
                    r = 0.36 * min(b - a, d - c)
                    p, q = S((a + b) / 2, (c + d) / 2, 0), S((a + b) / 2, (c + d) / 2, top + r * 0.7)
                    self.can(p, q, r, self.rng.choice(("Metal", "Dark", "Grey")), 12)
                else:
                    self.slab(S, a + i, b - i, c + i, d - i, self.rng.uniform(0.25, 1.3) * top + 0.05, self.rng.choices(("Dark", "Grey", "Metal", "White", "Foil"), (5, 3, 2, 1, 0.5))[0], 0.04)

    # ---- solids
    def box(self, centre, size, mat, rot=None, bevel=0.06):
        rot = rot or Matrix.Identity(3)
        c, h = Vector(centre), Vector(size) / 2
        for ax in range(3):
            u, v = (ax + 1) % 3, (ax + 2) % 3
            for s in (1, -1):
                eu, ev, n = Vector(), Vector(), Vector()
                eu[u], ev[v], n[ax] = 1, s, s
                hu, hv = h[u], h[v]
                S = flat(c + rot @ (n * h[ax]) - rot @ eu * hu - rot @ ev * hv, rot @ eu, rot @ ev)
                b = min(bevel, hu * 0.3, hv * 0.3, h[ax] * 0.3)
                P = [S(b, b, 0), S(2 * hu - b, b, 0), S(2 * hu - b, 2 * hv - b, 0), S(b, 2 * hv - b, 0)]
                O = [S(0, 0, -b), S(2 * hu, 0, -b), S(2 * hu, 2 * hv, -b), S(0, 2 * hv, -b)]
                uv = [(0, 0), (2 * hu / TILE, 0), (2 * hu / TILE, 2 * hv / TILE), (0, 2 * hv / TILE)]
                self.face(P, uv, mat)
                for k in range(4):
                    q = (k + 1) % 4
                    self.face((O[k], O[q], P[q], P[k]), (uv[k], uv[q], uv[q], uv[k]), mat)

    def lathe(self, profile, mat, seg=48, centre=Vector(), axis=None, tint=0.5):
        """Surface of revolution about local X through (x, r) points."""
        m, c = axis or Matrix.Identity(3), Vector(centre)
        rows, uvs, s = [], [], 0.0
        rmax = max(r for _, r in profile)
        for j, (x, r) in enumerate(profile):
            if j:
                s += math.hypot(x - profile[j - 1][0], r - profile[j - 1][1])
            rows.append([c + m @ Vector((x, -r * math.sin(2 * math.pi * k / seg), r * math.cos(2 * math.pi * k / seg))) for k in range(seg)])
            uvs.append([(2 * math.pi * rmax * k / seg / TILE, s / TILE) for k in range(seg)])
        self.strip(rows, uvs, mat, tint, closed=True)

    def can(self, a, b, r, mat, seg=16, r2=None, tint=0.5):
        a, b = Vector(a), Vector(b)
        L, r2 = (b - a).length, r if r2 is None else r2
        e = min(0.12 * r, 0.1 * L)
        self.lathe([(0, 0.001), (0, r - e), (e, r), (L - e, r2), (L, r2 - e), (L, 0.001)], mat, seg, a, frame_to(b - a), tint)

    def pipe(self, pts, r, mat, seg=8, tint=0.5):
        for a, b in zip(pts[:-1], pts[1:]):
            a, b = Vector(a), Vector(b)
            if (b - a).length > 1e-4:
                self.lathe([(-r * 0.3, r), ((b - a).length + r * 0.3, r)], mat, seg, a, frame_to(b - a), tint)

    def beam(self, a, b, w, mat="Dark", bevel=0.04):
        a, b = Vector(a), Vector(b)
        self.box((a + b) / 2, ((b - a).length, w, w), mat, frame_to(b - a), bevel)

    def truss(self, a, b, half, cell, chord=0.5, lace=0.28, mat="Dark", sides=4, twist=0.0):
        """Lattice girder from a to b with `sides` chords."""
        a, b = Vector(a), Vector(b)
        R, L = frame_to(b - a), (b - a).length
        n = max(1, round(L / cell))
        ang = [2 * math.pi * k / sides + math.pi / sides + twist for k in range(sides)]
        off = [R @ Vector((0, half * math.sin(t), half * math.cos(t))) for t in ang]
        at = [a + (b - a) * i / n for i in range(n + 1)]
        for o in off:
            self.beam(a + o, b + o, chord, mat)
        for i in range(n + 1):
            for k in range(sides):
                q = (k + 1) % sides
                self.pipe([at[i] + off[k], at[i] + off[q]], lace * 0.6, mat, 6)
                if i < n:
                    p, r = (k, q) if (i + k) % 2 else (q, k)
                    self.pipe([at[i] + off[p], at[i + 1] + off[r]], lace * 0.5, mat, 6)

    def text(self, body, centre, right, up, height, mat, font="bahnschrift.ttf", raise_m=0.02):
        """Painted lettering: flat glyph shapes just proud of the hull."""
        cu = bpy.data.curves.new("t", "FONT")
        cu.body, cu.align_x, cu.align_y, cu.size = body, "CENTER", "CENTER", height
        path = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", font)
        if os.path.exists(path):
            cu.font = bpy.data.fonts.load(path, check_existing=True)
        cu.resolution_u = 3
        o = bpy.data.objects.new("t", cu)
        bpy.context.scene.collection.objects.link(o)
        me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        c, r, u = Vector(centre), Vector(right).normalized(), Vector(up).normalized()
        n = r.cross(u)
        for p in me.polygons:
            q = [me.vertices[i].co for i in p.vertices]
            self.face([c + r * k.x + u * k.y + n * raise_m for k in q], [(k.x / TILE, k.y / TILE) for k in q], mat, 0.5)
        bpy.data.objects.remove(o)

    def text_round(self, body, S, u, v, height, mat, along=True, raise_m=0.02):
        """Lettering wrapped on a surface; along: reads along v, else round u."""
        k = Kit("t")
        k.text(body, (0, 0, 0), X, Y, height, mat, raise_m=0)
        for f in k.f:
            q = [Vector(k.v[i]) for i in f]
            self.face([S(u - p.y, v + p.x, raise_m) if along else S(u + p.x, v + p.y, raise_m) for p in q], [(p.x / TILE, p.y / TILE) for p in q], mat, 0.5)

    # ---- finish
    def build(self, sharp_deg=32.0, ao=True, ao_distance=6.0, samples=24, merge=0.002):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.v, [], self.f)
        uvl = me.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", [x for uv in self.uv for x in uv])
        me.polygons.foreach_set("material_index", self.m)
        for m in self.mats:
            me.materials.append(bpy.data.materials["HW_" + m])
        tint = me.attributes.new("Tint", "FLOAT", "FACE")
        tint.data.foreach_set("value", self.c)
        o = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(o)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bm.to_mesh(me)
        bm.free()
        me.validate()
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.set_sharp_from_angle(angle=math.radians(sharp_deg))
        col = me.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
        me.color_attributes.active_color = col
        self.obj = o
        if ao:
            scn = bpy.context.scene
            scn.render.engine = "CYCLES"
            scn.cycles.device, scn.cycles.samples = "CPU", samples
            if not scn.world:
                scn.world = bpy.data.worlds.new("w")
            scn.world.light_settings.distance = ao_distance
            scn.render.bake.target = "VERTEX_COLORS"
            for x in scn.objects:
                x.select_set(x == o)
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.bake(type="AO")
        n = len(me.loops)
        c = [0.0] * (4 * n)
        col = me.color_attributes["Col"]
        col.data.foreach_get("color", c)
        t = [0.0] * len(me.polygons)
        me.attributes["Tint"].data.foreach_get("value", t)
        for p in me.polygons:
            for i in p.loop_indices:
                a = c[4 * i] if ao else 1.0
                c[4 * i:4 * i + 4] = (a, 0.0, t[p.index], 1.0)
        col.data.foreach_set("color", c)
        me.attributes.remove(me.attributes["Tint"])
        print("[kit] %s: %d triangles, slots %s" % (self.name, sum(len(p.vertices) - 2 for p in me.polygons), self.mats))
        return o


def export(o, folder, name):
    os.makedirs(folder, exist_ok=True)
    for x in bpy.context.scene.objects:
        x.select_set(x == o)
    bpy.context.view_layer.objects.active = o
    path = os.path.join(folder, name + ".glb")
    images = {}
    mats = [m for m in o.data.materials]
    for i, m in enumerate(mats):  # slot names only: the game has its own materials
        n = "SLOT_" + m.name
        o.data.materials[i] = bpy.data.materials.get(n) or bpy.data.materials.new(n)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_yup=True,
                              export_materials="EXPORT", export_vertex_color="ACTIVE", export_all_vertex_colors=False)
    for i, m in enumerate(mats):
        o.data.materials[i] = m
    print("[kit] wrote %s %.1f MB" % (path, os.path.getsize(path) / 1e6))


def render(name, eye, target, lens=35.0, size=(1600, 900), samples=32, sun=(0.5, -0.7, 0.5), fill=0.02, clip=5000.0):
    """Sunlit preview in black space."""
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.device, scn.cycles.samples, scn.cycles.use_denoising = "CPU", samples, True
    scn.cycles.max_bounces = 3
    scn.render.resolution_x, scn.render.resolution_y = size
    scn.view_settings.view_transform = "AgX"
    if not scn.world:
        scn.world = bpy.data.worlds.new("w")
    scn.world.use_nodes = True
    if "Background" not in scn.world.node_tree.nodes:
        bg = scn.world.node_tree.nodes.new("ShaderNodeBackground")
        out = scn.world.node_tree.nodes.new("ShaderNodeOutputWorld")
        scn.world.node_tree.links.new(bg.outputs[0], out.inputs[0])
    scn.world.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.65, 1.0, 1)
    scn.world.node_tree.nodes["Background"].inputs[1].default_value = fill
    if "Sun" not in scn.objects:
        l = bpy.data.lights.new("Sun", "SUN")
        l.energy, l.angle = 5.0, 0.009
        scn.collection.objects.link(bpy.data.objects.new("Sun", l))
    scn.objects["Sun"].rotation_euler = Vector(sun).to_track_quat("Z", "Y").to_euler()
    cam = bpy.data.cameras.new("cam")
    cam.lens, cam.clip_end, cam.clip_start = lens, clip, 0.5
    co = bpy.data.objects.new("cam", cam)
    scn.collection.objects.link(co)
    co.location = eye
    co.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    scn.camera = co
    scn.render.filepath = os.path.join(PREVIEW, name + ".png")
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(co)
