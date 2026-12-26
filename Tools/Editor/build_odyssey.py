# Blender (headless): the starship Odyssey - our own design, not a replica of any film's.
#   "C:\Program Files\Blender Foundation\Blender 5.1\blender.exe" -b --python Tools/Editor/build_odyssey.py [-- preview] [ring|core]
# (ring and core can be built at the same time in two processes)
# Ship frame: metres, +X forward, origin at the habitat ring's centre. 545 m long, 222 m across.
#   Dust shield and docking boom (port face at x = +200), command hull, habitat ring (20 modules,
#   deck radius 100 m, 2.99 rpm = 1 g), propellant tanks on a girder spine, radiators, and three
#   fusion engines (exits at x = -345, 21 m off the axis).
# Output: SourceArt/Models/Vehicles/Odyssey/*.glb. See CLAUDE.md "Missions" (Odyssey).
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import hardsurface as hs  # noqa: E402
from hardsurface import Kit, Matrix, Vector, X, flat, frame_to, tube  # noqa: E402

OUT = os.path.join(hs.REPO, "SourceArt", "Models", "Vehicles", "Odyssey")
R_IN, R_OUT, HALF_W, MODULES = 93.0, 109.0, 15.0, 20
PORT_X, EXIT_X, ENGINE_R = 200.0, -345.0, 21.0
WHITE = (("White", 8), ("Grey", 1.6), ("Dark", 0.5), ("Orange", 0.12))
TECH = (("White", 2), ("Grey", 4), ("Dark", 3), ("Metal", 1))
rng = random.Random(11)


def radial(a):
    return Vector((0, math.sin(a), math.cos(a)))


def prism(kit, poly, A, B, T, origin, length, **plate):
    """Plated flat faces of a prism: polygon (a, b) in axes A, B swept `length` along T. Returns the face surfaces."""
    origin = Vector(origin)
    mid = Vector((sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)))
    out = []
    for i in range(len(poly)):
        p, q = Vector(poly[i]), Vector(poly[(i + 1) % len(poly)])
        e = q - p
        u = (A * e.x + B * e.y).normalized()
        away = A * ((p + q) / 2 - mid).x + B * ((p + q) / 2 - mid).y
        at = origin + A * p.x + B * p.y
        S = flat(at, u, T) if u.cross(T).dot(away) > 0 else flat(at + T * length, u, -T)
        out.append((S, e.length))
        kw = dict(plate)
        custom = kw.pop("custom", {})
        if i in custom:
            custom[i](S, e.length, length)
        elif kw:
            kit.plate(S, 0, e.length, 0, length, **kw)
    return out


def windows(kit, win, S, u0, u1, v0, v1, along_v, size=(1.5, 0.95), pitch=2.3, h=0.16, dark=0.22):
    """A black glazing band with frames and rows of lit panes."""
    kit.slab(S, u0, u1, v0, v1, h - 0.03, "Black", 0.04, tint=0.4)
    w, l = (v1 - v0, u1 - u0) if along_v else (u1 - u0, v1 - v0)
    n = int((w - 0.6) / pitch)
    for i in range(n):
        if rng.random() < 0.06:
            continue
        c = (w - n * pitch) / 2 + (i + 0.5) * pitch
        a, b = c - size[0] / 2, c + size[0] / 2
        lo, hi = l / 2 - size[1] / 2, l / 2 + size[1] / 2
        r = (u0 + lo, u0 + hi, v0 + a, v0 + b) if along_v else (u0 + a, u0 + b, v0 + lo, v0 + hi)
        tint = 0.04 if rng.random() < dark else rng.uniform(0.45, 1.0)
        win.face((S(r[0], r[2], h), S(r[1], r[2], h), S(r[1], r[3], h), S(r[0], r[3], h)), ((0, 0), (1, 0), (1, 1), (0, 1)), "Window", tint)
        f = 0.1
        for q in ((r[0] - f, r[1] + f, r[2] - f, r[2]), (r[0] - f, r[1] + f, r[3], r[3] + f), (r[0] - f, r[0], r[2], r[3]), (r[1], r[1] + f, r[2], r[3])):
            kit.slab(S, *q, h + 0.09, "Grey", 0.02, base=h - 0.03, tint=0.5)


def ring():
    k, win = Kit("Odyssey_Ring", 3), Kit("Odyssey_RingWindows", 4)
    step = 2 * math.pi / MODULES
    c = 3.6
    poly = [(-HALF_W + c, R_IN), (HALF_W - c, R_IN), (HALF_W, R_IN + c), (HALF_W, R_OUT - c), (HALF_W - c, R_OUT), (-HALF_W + c, R_OUT), (-HALF_W, R_OUT - c), (-HALF_W, R_IN + c)]
    for m in range(MODULES):
        a = m * step
        D = radial(a)
        T = radial(a + math.pi / 2)
        L = 2 * (R_IN + 5) * math.tan(step / 2) - 3.0
        o = -T * L / 2
        tech = m % 5 == 2

        def side(S, w, l, k=k):
            k.plate(S, 0, w * 0.12, 0, l, 4.0, WHITE, detail=0.1)
            windows(k, win, S, w * 0.12, w * 0.42, 0.5, l - 0.5, True)
            k.plate(S, w * 0.42, w * 0.56, 0, l, 3.0, WHITE, detail=0.3)
            windows(k, win, S, w * 0.56, w * 0.86, 0.5, l - 0.5, True)
            k.plate(S, w * 0.86, w, 0, l, 4.0, WHITE, detail=0.1)

        def roof(S, w, l, k=k):  # inner side: skylights over the garden decks
            k.plate(S, 0, w * 0.3, 0, l, 5.0, WHITE, detail=0.2)
            for i in range(4):
                windows(k, win, S, w * 0.32, w * 0.68, l * (i + 0.06) / 4, l * (i + 0.94) / 4, False, (1.15, l / 4 * 0.72), 1.4, dark=0.0)
            k.plate(S, w * 0.7, w, 0, l, 5.0, WHITE, detail=0.2)
        custom = {} if tech else {2: side, 6: side}
        if m % 5 in (0, 3):
            custom[0] = roof
        prism(k, poly, X, D, T, o, L, size=5.5, mats=TECH if tech else WHITE, detail=0.45 if tech else 0.14, height=(0.08, 0.34), custom=custom)
        for s in (-1, 1):  # bulkheads and the ribbed passage to the next module
            at = T * (s * L / 2)
            pts = [at + X * p[0] + D * p[1] for p in poly]
            k.face(pts if s < 0 else pts[::-1], [(p[0] / 5, p[1] / 5) for p in (poly if s < 0 else poly[::-1])], "Dark", 0.4)
            for fr in (0.0, 1.0):  # collar frame round the module end
                q = 0.45 + 0.25 * fr
                ps = [(p[0] * (1 + q / HALF_W), 101 + (p[1] - 101) * (1 + q / 8)) for p in poly]
                for i in range(8):
                    A, B = ps[i], ps[(i + 1) % 8]
                    k.beam(at * (1 - 0.055 * (fr + 0.5)) + X * A[0] + D * A[1], at * (1 - 0.055 * (fr + 0.5)) + X * B[0] + D * B[1], 0.7, "Dark" if fr else "Metal")
        n = radial(a + step / 2)
        nt = radial(a + step / 2 + math.pi / 2)
        for i in range(5):
            k.box(n * 102 + nt * (i - 2) * 0.95, (22 - (i % 2) * 1.4, 0.5, 11 - (i % 2)), "Dark" if i % 2 else "Metal", Matrix((X, nt, n)).transposed())
        # lettering and stripe on the outer hull
        if m % 5 == 0:
            k.text("ODYSSEY", D * (R_OUT + 0.36), -T, X, 6.2, "Black")
        if m % 5 == 1:
            k.text("%02d" % (m + 1), D * (R_OUT + 0.36) + X * 6, -T, X, 5.0, "Orange")
    # continuous keel rails and conduits round the outside
    seg = 160
    for x, r, w, mat in ((-9, R_OUT + 0.9, 0.35, "Dark"), (9, R_OUT + 0.9, 0.35, "Dark"), (-12.6, R_IN - 0.4, 0.3, "Metal"), (12.6, R_IN - 0.4, 0.3, "Copper")):
        pts = [radial(2 * math.pi * i / seg) * r / math.cos(math.pi / MODULES) * (1 if r > 100 else math.cos(math.pi / MODULES)) + X * x for i in range(seg + 1)]
        k.pipe(pts, w, mat, 6)
    # spokes: lift shaft with plated casing between two lattice girders, tension cables
    for s in range(5):
        a = s * 2 * math.pi / 5
        D, T = radial(a), radial(a + math.pi / 2)
        S = tube(22, 3.3, R_IN - 3, 3.3, axis=Matrix((D, X, D.cross(X))).transposed())
        k.plate(S, 0, S.round, 0, S.length, 5.0, WHITE, detail=0.12)
        for x in (-7.5, 7.5):
            k.truss(D * 20 + X * x, D * (R_IN - 0.5) + X * x, 1.5, 4.4, 0.42, 0.26, sides=3)
        k.box(D * (R_IN - 2.4), (24, 9, 5), "Grey", Matrix((X, T, D)).transposed(), 0.4)
        k.box(D * (R_IN - 6), (18, 7.5, 3), "White", Matrix((X, T, D)).transposed(), 0.4)
        for i in range(1, 6):
            k.lathe([(0, 3.5), (0, 4.1), (1.0, 4.1), (1.0, 3.5)], "Dark", 24, D * (22 + i * 11.5), Matrix((D, X, D.cross(X))).transposed())
        b = a + math.pi / 5
        for sgn in (-1, 1):
            k.pipe([radial(b) * 17 + X * 12 * sgn, radial(b - sgn * 0.16) * (R_IN - 0.5) + X * 9 * sgn], 0.14, "Metal", 5)
    # hub drum
    S = tube(-15, 19, 15, 19)
    k.plate(S, 0, S.round, 0, S.length, 6.0, WHITE, detail=0.3)
    k.lathe([(-15, 10), (-15, 19), (-13.8, 20.2), (-12.6, 19)], "Metal", 72)
    k.lathe([(12.6, 19), (13.8, 20.2), (15, 19), (15, 10)], "Metal", 72)
    return k, win


def core():
    k, win = Kit("Odyssey_Core", 5), Kit("Odyssey_CoreWindows", 6)
    # ---- bearings and neck
    for x0, x1 in ((15.6, 22), (-22, -15.6)):
        k.lathe([(x0, 11), (x0, 16), (x1, 16), (x1, 11)], "Metal", 64)
        for i in range(24):
            D = radial(i * math.pi / 12)
            k.box(D * 16.3 + X * (x0 + x1) / 2, (5.0, 1.1, 1.0), "Dark", Matrix((X, D.cross(X), D)).transposed())
    S = tube(22, 11, 58, 11)
    k.plate(S, 0, S.round, 0, S.length, 6.0, WHITE, detail=0.28)
    for x in (34, 47):   # radial laboratory modules with their own docking ports
        for i in range(4):
            D = radial(i * math.pi / 2 + math.pi / 4)
            ax = Matrix((D, X, D.cross(X))).transposed()
            S = tube(11, 4.4, 27, 4.4, X * x, ax)
            k.plate(S, 0, S.round, 0, S.length, 4.0, WHITE, detail=0.12)
            k.lathe([(27, 4.7), (28.5, 3.4), (29.2, 3.4), (29.2, 2.6), (30.4, 2.4), (30.4, 1.9), (29.6, 1.9), (29.6, 0.01)], "Metal", 36, X * x, ax)
    # ---- command hull: long octagon, stepped and tapering, with galleries
    def octagon(r, w=1.25):
        t = math.tan(math.pi / 8)
        return [(-r * t * w, r * 0.85), (r * t * w, r * 0.85), (r * w, r * t * 0.85), (r * w, -r * t * 0.85), (r * t * w, -r * 0.85), (-r * t * w, -r * 0.85), (-r * w, -r * t * 0.85), (-r * w, r * t * 0.85)]
    A, B = Vector((0, 1, 0)), Vector((0, 0, 1))
    sections = [(58, 66, 14.5, TECH), (67, 98, 19, WHITE), (99.5, 118, 16.5, WHITE), (119, 134, 13, WHITE), (134.6, 141, 10.5, TECH)]
    for n, (x0, x1, r, mats) in enumerate(sections):
        poly = octagon(r)

        def gallery(S, w, l, n=n):
            rows = 3 if n == 1 else 2
            k.plate(S, 0, w, 0, l * 0.06, 3.0, WHITE, detail=0.0)
            for i in range(rows):
                a, b = w * (i + 0.12) / rows, w * (i + 0.72) / rows
                windows(k, win, S, a, b, l * 0.08, l * 0.92, True, (1.7, min(1.1, (b - a) * 0.55)), 2.5)
                k.plate(S, b, w * (i + 1.12) / rows if i + 1 < rows else w, l * 0.06, l, 3.0, WHITE, detail=0.25)
            k.plate(S, 0, w * 0.12 / rows, l * 0.06, l, 2.0, WHITE, detail=0.0)
        custom = {2: gallery, 6: gallery, 1: gallery, 7: gallery} if n in (1, 2) else ({0: gallery, 4: gallery} if n == 3 else {})
        prism(k, poly, A, B, X, X * x0, x1 - x0, size=6.5, mats=mats, detail=0.2 if mats is WHITE else 0.5, height=(0.1, 0.5), bevel=0.08, custom=custom)
        for x, s in ((x0, -1), (x1, 1)):
            pts = [X * x + A * p[0] + B * p[1] for p in poly]
            k.face(pts if s < 0 else pts[::-1], [(p[0] / 5, p[1] / 5) for p in (poly if s < 0 else poly[::-1])], "Dark", 0.4)
            S = flat(X * x + A * (-r * 0.55) * s + B * (-r * 0.42), A * s, B)
            k.plate(S, 0, r * 1.1, 0, r * 0.84, 3.5, TECH, detail=0.4, under=None)
    # shuttle bays: deep framed mouths low on both flanks, lit from within
    for s in (-1, 1):
        S = flat((78 if s > 0 else 94, 23.75 * s, -4.2), X * s, B)
        S = flat((74 if s < 0 else 90, 23.76 * s, -5.4), X * (1 if s < 0 else -1), B)
        k.slab(S, 0, 16, -5.2, -0.6, 0.9, "Dark", 0.3)
    # sensor blister, dishes and masts on the dorsal and ventral hull
    for z, sgn in ((16.4, 1), (-16.4, -1)):
        k.can((82, 0, z - sgn), (82, 0, z + 2.2 * sgn), 5.2, "Grey", 40)
        prof = [(3.2 * math.sin(t), 4.6 * math.cos(t)) for t in [i * math.pi / 18 for i in range(9)]] + [(3.2, 0.01)]
        k.lathe(prof, "White", 40, (82, 0, z + 2.2 * sgn), frame_to((0, 0, sgn)))
        for i, (x, y, h) in enumerate(((92, 4, 15), (94, -4, 11), (72, 0, 18))):
            k.pipe([(x, y, z - sgn), (x, y, z + h * sgn)], 0.22, "Metal", 6)
            k.pipe([(x, y - 1.6, z + h * 0.7 * sgn), (x, y + 1.6, z + h * 0.7 * sgn)], 0.12, "Metal", 5)
        base = Vector((108, 0, 14 * sgn))
        tip = base + Vector((0, 0, 9 * sgn))
        k.beam(base, tip, 1.1, "Dark")
        ax = frame_to(Vector((0.7, 0.35, 0.8 * sgn)))
        k.lathe([(2.2 * (r / 7.0) ** 2, r) for r in [0.02, 1, 2, 3, 4, 5, 6, 7]] + [(2.45, 7.0), (2.0, 6.6)] + [(2.2 * (r / 7.0) ** 2 - 0.3, r) for r in (5, 3, 1, 0.02)], "White", 48, tip, ax)
        for i in range(3):
            D = ax @ Vector((2.0, 6.4 * math.sin(i * 2.094), 6.4 * math.cos(i * 2.094)))
            k.pipe([tip + D, tip + ax @ Vector((6.4, 0, 0))], 0.1, "Metal", 5)
        k.can(tip + ax @ Vector((5.8, 0, 0)), tip + ax @ Vector((7.0, 0, 0)), 0.5, "Dark", 12)
    # ---- docking boom through the dust shield
    k.truss((141, 0, 0), (168, 0, 0), 6.0, 5.4, 0.6, 0.36)
    S = tube(141, 3.4, 184, 3.4)
    k.plate(S, 0, S.round, 0, S.length, 4.0, WHITE, detail=0.2)
    k.lathe([(184, 3.4), (185, 5.4), (192, 5.4), (194, 4.4), (194.5, 4.4), (194.5, 3.2), (198.6, 3.2), (198.8, 3.0), (PORT_X - 0.4, 3.0), (PORT_X, 2.7), (PORT_X, 2.1), (PORT_X - 1.5, 2.0), (PORT_X - 1.5, 0.01)], "Metal", 56)
    S = tube(185.3, 5.45, 191.7, 5.45)
    k.plate(S, 0, S.round, 0, S.length, 3.0, TECH, detail=0.3)
    for i in range(12):
        D = radial(i * math.pi / 6)
        k.box(D * 3.5 + X * 197, (1.6, 0.5, 0.7), "Dark", Matrix((X, D.cross(X), D)).transposed())
    # shield: three staggered layers of plates on a spider frame, the front one scarred bare metal
    for layer, (x, r0, r1, mats) in enumerate(((168, 7, 31, TECH), (171, 7, 35, (("Grey", 3), ("Dark", 2), ("Copper", 0.6))), (174.5, 6.4, 38, (("Grey", 6), ("White", 3), ("Dark", 1), ("Copper", 0.5))))):
        rings = 5
        for j in range(rings):
            a0, a1 = r0 + (r1 - r0) * j / rings, r0 + (r1 - r0) * (j + 1) / rings
            S = tube(x - a0 * 0.10, a0, x - a1 * 0.10 + 0.001, a1)
            # surface normal of this shallow cone faces -X; the back is what the ship sees, the front its mirror
            F = tube(-(x + 0.7) + a0 * 0.10, a0, -(x + 0.7) + a1 * 0.10 - 0.001, a1, axis=Matrix(((-1, 0, 0), (0, -1, 0), (0, 0, 1))))
            S.step = F.step = 1.6
            n = 6 + 3 * j
            for side in (S, F):
                for i in range(n):
                    u0, u1 = side.round * (i + 0.5 * (j % 2)) / n, side.round * (i + 1 + 0.5 * (j % 2)) / n
                    k.slab(side, u0 + 0.12, u1 - 0.12, 0.06, side.length - 0.06, rng.uniform(0.28, 0.42), k.rng.choices([m for m, _ in mats], [w for _, w in mats])[0], 0.08)
        for i in range(12):
            D = radial(i * math.pi / 6 + layer * 0.13)
            k.beam(D * r0 + X * (x - r0 * 0.1 + 0.1), D * r1 + X * (x - r1 * 0.1 + 0.1), 0.45, "Dark")
    for i in range(12):
        D = radial(i * math.pi / 6)
        k.beam(D * 27 + X * 165.5, D * 11 + X * 141, 0.7, "Dark")
        k.pipe([D * 33 + X * 170.8, D * 27 + X * 165.4], 0.3, "Metal", 6)
    # ---- spine: girder with a plated keel tube and feed lines
    k.truss((-22, 0, 0), (-236, 0, 0), 9.0, 10.7, 0.85, 0.5)
    S = tube(-236, 4.0, -22, 4.0)
    k.plate(S, 0, S.round, 0, S.length, 7.0, WHITE, detail=0.3)
    for i in range(8):
        D = radial(i * math.pi / 4 + 0.2)
        k.pipe([D * 5.6 + X * -22, D * 5.6 + X * -236], 0.42 if i % 2 else 0.6, ("Metal", "Copper", "Foil", "Dark")[i % 4], 8)
    for x in range(-228, -24, 21):
        k.lathe([(x, 4.2), (x, 7.2), (x + 0.9, 7.2), (x + 0.9, 4.2)], "Dark", 40)
    # ---- propellant tanks: four bays of six capsules, foil under strapped plates
    for bay, x in enumerate((-47, -92, -137, -182)):
        for i in range(6):
            D = radial(i * math.pi / 3 + (bay % 2) * math.pi / 6)
            c = D * 23.5 + X * x
            r, h = 9.6, 11.0
            arc = [(-h - r * 0.8 * math.cos(t), r * math.sin(t)) for t in [j * math.pi / 16 for j in range(9)]]
            foil = bay in (1, 2)
            k.lathe([(a, max(b, 0.02)) for a, b in arc] + [(-a, max(b, 0.02)) for a, b in reversed(arc)], "Foil" if foil else "White", 48, c, tint=0.5)
            if not foil:
                S = tube(-h + 0.6, r, h - 0.6, r, c)
                k.plate(S, 0, S.round, 0, S.length, 7.5, (("White", 9), ("Grey", 1)), (0.05, 0.12), 0.05, 0.03, None)
            for q in (-h, -h / 3, h / 3, h):
                k.lathe([(q - 0.45, r), (q - 0.45, r + 0.4), (q + 0.45, r + 0.4), (q + 0.45, r)], "Dark", 48, c)
            for q in (-h, h):   # cradle to the girder
                k.beam(X * (x + q) + D * 9, X * (x + q) + D * 14.2, 1.3, "Dark")
                T = D.cross(X)
                for s in (-1, 1):
                    k.pipe([X * (x + q) + D * 9 + T * 6 * s, c + X * q - D * 5.8 + T * 7.6 * s], 0.35, "Dark", 6)
            k.pipe([c - X * (h + r * 0.8), c - X * (h + r * 0.8 + 1.6), X * (x - h - r * 0.8 - 1.6) + D * 6], 0.5, "Metal", 8)
            if i % 2 == 0 and not foil:
                S = tube(-h, r, h, r, c)
                a = math.atan2(D.y, D.z)
                k.text_round("LH2  %d-%d" % (bay + 1, i + 1), S, -a * r, h, 2.6, "Dark", True, 0.16)
    # ---- radiators: six long blades of tube panels in frames
    for i in range(6):
        D = radial(i * math.pi / 3 + math.pi / 6)
        N = D.cross(X)
        for j in range(4):
            x0 = -238 + j * -13.5
            r0, r1 = 25.0, 86.0 - abs(j - 1.2) * 7
            for s in (1, -1):
                S = flat(X * (x0 - 12.7 if s > 0 else x0) + D * r0 + N * 0.18 * s, X * s, D)
                if S(0, 0, 1).dot(N) * s < S(0, 0, 0).dot(N) * s:
                    S = flat(X * (x0 if s > 0 else x0 - 12.7) + D * r0 + N * 0.18 * s, X * -s, D)
                n = 6
                for q in range(n):
                    k.slab(S, 0.15, 12.55, (r1 - r0) * q / n + 0.12, (r1 - r0) * (q + 1) / n - 0.12, 0.2, "Radiator", 0.04)
            for e in (x0, x0 - 12.7):
                k.beam(X * e + D * (r0 - 13), X * e + D * (r1 + 0.6), 0.62, "Metal")
            k.beam(X * x0 + D * r1, X * (x0 - 12.7) + D * r1, 0.6, "Metal")
            k.beam(X * x0 + D * r0, X * (x0 - 12.7) + D * r0, 0.9, "Dark")
        k.truss(X * -238 + D * 14, X * -291 + D * 14, 1.6, 5, 0.4, 0.26, sides=3)
    # ---- engine section: shadow shield, reactor block, thrust frame, three engines
    k.lathe([(-236, 5), (-236, 21), (-238, 23), (-241, 23), (-243, 15)], "Dark", 72)
    for i in range(36):
        D = radial(i * math.pi / 18)
        k.box(D * 23.2 + X * -239.5, (2.2, 2.2, 0.8), "Grey" if i % 3 else "Orange", Matrix((X, D.cross(X), D)).transposed())
    for x0, x1, r, mats, det in ((-262, -243, 13.5, TECH, 0.55), (-281, -264, 15.5, WHITE, 0.3), (-292, -282.5, 12.5, TECH, 0.6)):
        S = tube(x0, r, x1, r)
        k.plate(S, 0, S.round, 0, S.length, 6.0, mats, (0.12, 0.6), 0.08, det, bevel=0.09)
        for x, s in ((x0, -1), (x1, 1)):
            k.lathe([(x, 0.02), (x, r)] if s < 0 else [(x, r), (x, 0.02)], "Dark", 64)
    for e in range(3):
        D = radial(e * 2 * math.pi / 3)
        c = D * ENGINE_R
        k.beam(X * -272 + D * 10, X * -290 + D * ENGINE_R, 3.4, "Dark", 0.3)
        for s in (-1, 1):
            T = D.cross(X)
            k.beam(X * -262 + D * 10 + T * 7 * s, X * -297 + c + T * 5 * s, 1.3, "Metal", 0.1)
        # reaction chamber, coils, and a deep bell of cooling hoops
        S = tube(-306, 7.6, -286, 6.4, c)
        k.plate(S, 0, S.round, 0, S.length, 4.0, TECH, (0.1, 0.45), 0.07, 0.5)
        k.lathe([(-286, 6.4), (-284, 4.0), (-283, 0.02)], "Metal", 48, c)
        for i in range(5):
            x = -287.5 - i * 4.2
            k.lathe([(x + 1.0, 7.4), (x + 0.8, 9.3), (x - 0.8, 9.3), (x - 1.0, 7.4)], "Copper" if i % 2 else "Metal", 56, c)
        bell = []
        for i in range(17):
            t = i / 16
            bell.append((-308 - 37 * t, 5.2 + 8.6 * t ** 0.62))
        outer = [(x, r + 0.45) for x, r in bell]
        k.lathe([(-306, 7.6), (-307, 5.6)] + outer + [(EXIT_X, bell[-1][1])], "Metal", 72, c)
        for i in range(1, 17, 2):
            x, r = outer[i]
            k.lathe([(x + 0.5, r - 0.1), (x + 0.4, r + 0.55), (x - 0.4, r + 0.65), (x - 0.5, r - 0.1)][::1], "Dark" if i % 4 == 1 else "Metal", 72, c)
        for i in range(18):
            a = i * math.pi / 9
            off = radial(a)
            k.pipe([c + X * x + off * (r + 0.35) for x, r in outer[::2]], 0.22, "Copper" if i % 3 == 0 else "Metal", 5)
        # rim actuators and feed pipes
        for i in range(6):
            off = radial(i * math.pi / 3 + 0.3)
            k.pipe([c + X * -292 + off * 9.4, c + X * -309 + off * 9.6, c + X * -322 + off * 12.4], 0.5, "Dark", 7)
            k.can(c + X * -300 + off * 9.6, c + X * -307 + off * 9.6, 0.95, "Grey", 14)
    # reaction-control quads on the hull shoulders
    for x, r in ((63, 15.5), (137, 11.5), (-252, 14.6), (-285, 14)):
        for i in range(4):
            D = radial(i * math.pi / 2 + math.pi / 4)
            T = D.cross(X)
            p = X * x + D * r
            k.box(p, (3.2, 3.2, 2.2), "Grey", Matrix((X, T, D)).transposed(), 0.2)
            for d in (X, -X, T, -T):
                q = p + D * 0.6 + d * 1.5
                k.lathe([(0, 0.2), (0.9, 0.55), (0.9, 0.48), (0.1, 0.1)], "Metal", 14, q, frame_to(d))
    # names on the command hull
    for s in (-1, 1):
        k.text("ODYSSEY", (108.5, 0, 14.6 * s), X * s, Vector((0, 1, 0)), 5.4, "Black", raise_m=0.0)
    # hot inner faces of the engines: glow with thrust (own mesh)
    hot = Kit("Odyssey_Hot", 7)
    for e in range(3):
        c = radial(e * 2 * math.pi / 3) * ENGINE_R
        pts = [(EXIT_X, 13.8)] + [(-308 - 37 * i / 16, 5.2 + 8.6 * (i / 16) ** 0.62) for i in range(16, -1, -1)] + [(-307, 3.0), (-306.5, 0.02)]
        hot.lathe(pts, "Hot", 72, c)
    return k, win, hot


def main():
    hs.reset()
    parts = {}
    both = not {"ring", "core"} & set(sys.argv)
    if both or "ring" in sys.argv:
        k, win = ring()
        parts["Ring"], parts["RingWindows"] = k.build(), win.build(ao=False)
    if both or "core" in sys.argv:
        k, win, hot = core()
        parts["Core"], parts["CoreWindows"], parts["Hot"] = k.build(), win.build(ao=False), hot.build(ao=False)
    for name, o in parts.items():
        hs.export(o, OUT, name)
    if "preview" in sys.argv:
        hs.render("Odyssey_front", (430, -330, 190), (-20, 0, -5), 32, samples=20)
        hs.render("Odyssey_command", (190, -95, 42), (95, 0, 0), 30, samples=20)
        hs.render("Odyssey_aft", (-430, -190, 120), (-240, 0, 0), 34, samples=20, sun=(-0.4, -0.7, 0.5))


main()
print("[odyssey] done")
