# Blender (headless): the launch vehicle Garuda and its launch complex - our own designs.
#   "C:\Program Files\Blender Foundation\Blender 5.1\blender.exe" -b --python Tools/Editor/build_rocket.py [-- rocket|pad] [preview]
# Vehicle frame (metres, after build): +Z nose, origin on the axis at the engine exits; 97 m tall.
#   Two solid boosters (4.2 m), kerolox core (7.4 m, seven engines), hydrolox upper stage,
#   service module and crew capsule under a launch escape tower.
# Pad frame: origin on the ground under the vehicle; the vehicle stands DECK metres up on the launch
# table; flame trench along X, service tower on +X.
# Modelled lying along +X and stood up at the end. Output SourceArt/Models/Vehicles/{Garuda,LaunchComplex}/.
# Tables: Content/Vehicles/DataTables/DT_Vehicle*.csv. See CLAUDE.md "Vehicles".
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import hardsurface as hs  # noqa: E402
from hardsurface import Kit, Matrix, Vector, X, Y, Z, flat, frame_to, tube  # noqa: E402

BASE = os.path.join(hs.REPO, "SourceArt", "Models", "Vehicles")
DECK = 12.0
R, RB, OFF = 3.7, 2.1, 6.15   # core and booster radii, booster offset from the axis
rng = random.Random(5)


def radial(a):
    return Vector((0, math.sin(a), math.cos(a)))


def stand(k):
    """Modelled along +X -> standing along +Z (a proper rotation: x y z -> y z x)."""
    k.v = [(y, z, x) for x, y, z in k.v]


def skin(k, x0, x1, r0, r1=None, mat="White", rows=6.0, cols=8, c=Vector(), h=0.022, detail=0.0):
    """Smooth stage skin of large thin panels with hairline seams."""
    r1 = r0 if r1 is None else r1
    S = tube(x0, r0, x1, r1, c)
    S.step = 2 * math.pi * r0 / 96
    n = max(1, round(S.length / rows))
    for j in range(n):
        for i in range(cols):
            u0, u1 = S.round * (i + 0.5 * (j % 2)) / cols, S.round * (i + 1 + 0.5 * (j % 2)) / cols
            k.slab(S, u0 + 0.008, u1 - 0.008, S.length * j / n + 0.008, S.length * (j + 1) / n - 0.008, h, mat, 0.008, tint=0.45 + 0.22 * k.rng.random())
    k.lathe([(x0, r0), (x1, r1)], "Dark", 96, c)
    return S


def corrugated(k, x0, x1, r, mat, count=120, c=Vector()):
    """Intertank / interstage: skin with external stringers and ring frames."""
    k.lathe([(x0, r), (x1, r)], mat, 120, c)
    S = tube(x0, r, x1, r, c)
    p = S.round / count
    for i in range(count):
        k.slab(S, p * (i + 0.28), p * (i + 0.72), 0.12, S.length - 0.12, 0.055, mat, 0.02, tint=0.5)
    for x in (x0, x1 - 0.16):
        k.lathe([(x, r), (x, r + 0.09), (x + 0.16, r + 0.09), (x + 0.16, r)], mat, 120, c, tint=0.7)


def nozzle(k, c, exit_x, re, length, mat="Metal", tubes=48, hoops=5, inner="Hot"):
    """Bell with cooling tubes and stiffening hoops, throat, chamber and turbomachinery on top."""
    c = Vector(c)
    rt = re * 0.30
    pts = [(exit_x + length * (1 - t), rt + (re - rt) * t ** 0.62) for t in [i / 12 for i in range(13)]]
    k.lathe(pts + [(exit_x, re + 0.0)], mat, 48, c)
    k.lathe([(x, max(r - 0.035, 0.02)) for x, r in reversed(pts)] + [(exit_x + length + 0.02, 0.01)], inner, 48, c)
    for i in range(tubes):
        off = radial(2 * math.pi * i / tubes)
        k.pipe([c + X * x + off * (r + 0.012) for x, r in pts[::3]], 0.022 * re / 0.9, mat, 5, tint=0.35 + 0.3 * (i % 2))
    for i in range(hoops):
        x, r = pts[4 + round(8 * i / max(1, hoops - 1))]
        k.lathe([(x + 0.05, r), (x + 0.04, r + 0.07), (x - 0.04, r + 0.07), (x - 0.05, r)], "Metal", 48, c)
    top = exit_x + length
    k.lathe([(top, rt), (top + 0.25 * re, rt * 1.5), (top + 0.9 * re, rt * 1.6), (top + 1.0 * re, rt * 1.1), (top + 1.0 * re, 0.01)], "Metal", 28, c)
    # turbopump, preburner, ducts, gimbal struts
    a = rng.random() * 6.28
    d = radial(a) * re * 0.72
    k.can(c + X * (top - 0.1 * re) + d, c + X * (top + 0.95 * re) + d, re * 0.27, "Metal", 18)
    k.can(c + X * (top + 0.2 * re) + d, c + X * (top + 0.45 * re) + d, re * 0.36, "Dark", 18)
    k.pipe([c + X * (top + 0.9 * re) + d, c + X * (top + 1.25 * re) + d * 0.7, c + X * (top + 1.2 * re), c + X * (top + 0.9 * re)], re * 0.10, "Copper", 9)
    e = radial(a + 2.4) * re * 0.6
    k.pipe([c + X * (top - 0.35 * re) + e, c + X * (top + 0.5 * re) + e, c + X * (top + 1.5 * re) + e * 0.6], re * 0.12, "Metal", 9)
    k.pipe([c + X * (top - 0.5 * re) - d * 0.75, c + X * (top + 0.4 * re) - d, c + X * (top + 1.5 * re) - d * 0.8], re * 0.075, "Dark", 7)
    for s in (0.8, 2.9):
        g = radial(a + s) * re
        k.pipe([c + X * (top - 0.35 * re) + g * 0.52, c + X * (top + 1.35 * re) + g * 1.05], re * 0.055, "Grey", 7)


def hatch(k, S, u, v, w, l, mat="White", h=0.05):
    k.slab(S, u - w / 2 - 0.05, u + w / 2 + 0.05, v - l / 2 - 0.05, v + l / 2 + 0.05, h, "Grey", 0.02, base=0.0)
    k.slab(S, u - w / 2, u + w / 2, v - l / 2, v + l / 2, h + 0.03, mat, 0.02, base=h - 0.01)


def core_stage():
    k = Kit("Core", 21)
    # engines: one in the middle, six round it
    for i in range(7):
        c = Vector() if i == 6 else radial(i * math.pi / 3) * 2.45
        nozzle(k, c, 0.0, 0.92, 1.75)
    # base heat shield, boat-tail with fins and engine-bay doors
    k.lathe([(3.3, 0.02), (3.3, R + 0.15), (3.55, R + 0.25)], "Dark", 96)
    S = skin(k, 3.5, 8.8, R + 0.22, R + 0.03, "White", 2.6, 12)
    for i in range(12):
        hatch(k, S, S.round * (i + 0.25) / 12, 1.2 + 2.6 * (i % 2), 0.7, 0.9)
    for i in range(4):   # fins between the boosters
        a = math.pi / 2 + (0.72 if i % 2 else -0.72) + (math.pi if i > 1 else 0)
        D, T = radial(a), radial(a + math.pi / 2)
        o = X * 3.4 + D * (R + 0.1)
        for s in (1, -1):
            pts = [o + T * 0.16 * s, o + D * 2.4 + X * 0.2 + T * 0.05 * s, o + D * 2.4 + X * 1.7 + T * 0.05 * s, o + X * 4.6 + T * 0.16 * s]
            n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            k.face(pts if n.dot(T) * s > 0 else pts[::-1], [(p.x / 5, p.length / 5) for p in pts], "Dark", 0.5)
        k.beam(o + D * 2.4 + X * 0.2, o + D * 2.4 + X * 1.7, 0.12, "Metal", 0.02)
    # tanks and ringed intertanks
    skin(k, 8.8, 21.0, R, mat="White", rows=6.1)
    corrugated(k, 21.0, 25.2, R, "Grey")
    S = skin(k, 25.2, 47.4, R, mat="White", rows=5.55)
    k.lathe([(47.4, R + 0.02), (47.4, R + 0.09), (47.7, R + 0.09), (47.7, R)], "Metal", 120)
    for x in (12.0, 30.0, 41.0):  # painted roll-pattern blocks and orange band
        P = tube(x, R, x + 3.0, R)
        P.step = P.round / 96
        for q in (0, 2):
            k.slab(P, P.round * (q + 0.02) / 4 + 1.5, P.round * (q + 0.98) / 4 + 1.5, 0, P.length, 0.030, "Black", 0.004, 0.02, 0.4)
    k.lathe([(46.2, R + 0.024), (46.2, R + 0.031), (46.9, R + 0.031), (46.9, R + 0.024)], "Orange", 120)
    # cable raceways, LOX feed lines outside the lower tank, pressurisation pipes
    for a, w in ((0.35, 0.42), (0.35 + math.pi, 0.42)):
        D, T = radial(a), radial(a + math.pi / 2)
        for j in range(16):
            x = 8.6 + j * 2.42
            k.box(D * (R + 0.13) + X * (x + 1.2), (2.36, w, 0.24), "White", Matrix((X, T, D)).transposed(), 0.05)
    for a in (-0.30, math.pi - 0.30):
        D = radial(a)
        k.pipe([D * (R - 0.2) + X * 25.4, D * (R + 0.34) + X * 24.6, D * (R + 0.34) + X * 6.4, D * (R - 0.3) + X * 5.2], 0.24, "White", 14)
        for j in range(9):
            k.box(D * (R + 0.16) + X * (7.5 + j * 2.05), (0.18, 0.62, 0.5), "Grey", Matrix((X, D.cross(X), D)).transposed(), 0.03)
        for q in (0.16, 0.26):
            E = radial(a - q)
            k.pipe([E * (R + 0.08) + X * 9, E * (R + 0.08) + X * 47], 0.045, "Metal", 6)
    # vents, cameras, separation motors, umbilical plates
    for i in range(4):
        a = i * math.pi / 2 + 0.95
        P = tube(44.6, R, 47.0, R)
        u = -a * R
        hatch(k, P, u, 1.0, 0.8, 1.1, "Grey")
        D = radial(a)
        k.lathe([(0, 0.16), (0.32, 0.2), (0.32, 0.15), (0.05, 0.1)], "Metal", 18, D * (R + 0.05) + X * 45.6, frame_to(D))
    k.box(radial(math.pi / 2 * 0) * (R + 0.12) + X * 23, (1.5, 1.1, 0.3), "Dark", Matrix((X, Y, Z)).transposed(), 0.05)
    # booster attachment: forward fittings and aft struts
    for s in (1, -1):
        D = Z * s
        k.box(D * (R + 0.2) + X * 38.8, (1.3, 0.8, 0.7), "Metal", None, 0.06)
        for q in (-1, 1):
            k.pipe([D * (R - 0.05) + Y * 1.3 * q + X * 7.4, D * (OFF - RB + 0.4) + Y * 0.9 * q + X * 7.0], 0.13, "Metal", 10)
    # name up the side (toward the cameras, both faces)
    for a in (math.pi / 2, -math.pi / 2):
        P = tube(25.2, R, 47.4, R)
        k.text_round("GARUDA", P, -a * R, 11.8, 2.1, "Black", True, 0.034)
    # interstage: dark composite with hot-staging vents
    corrugated(k, 47.7, 54.2, R, "Black", 90)
    P = tube(47.7, R, 54.2, R)
    for i in range(18):
        k.slab(P, P.round * (i + 0.2) / 18, P.round * (i + 0.8) / 18, 5.0, 5.9, 0.08, "Dark", 0.02)
    return k


def booster(s):
    k = Kit("Booster", 22)
    c = Z * OFF * s
    nozzle(k, c, 0.35, 1.45, 2.9, "Dark", 0, 3)
    k.lathe([(2.7, 0.6), (2.6, RB + 0.42), (3.0, RB + 0.45), (5.2, RB + 0.06), (5.2, RB)], "White", 72, c)
    for i in range(24):
        D = radial(i * math.pi / 12)
        k.box(c + D * (RB + 0.33) + X * 3.55, (1.3, 0.1, 0.22), "Grey", Matrix((X, D.cross(X), D)).transposed(), 0.03)
    segs = [5.2, 13.6, 22.0, 30.4, 37.4]
    for i, (a, b) in enumerate(zip(segs[:-1], segs[1:])):
        skin(k, a + 0.18, b - 0.18, RB, mat="White", rows=9, cols=3, c=c, h=0.012)
        # field joint: raised clevis bands with pins, heater cover
        k.lathe([(b - 0.32, RB), (b - 0.30, RB + 0.07), (b + 0.30, RB + 0.07), (b + 0.32, RB)], "Grey", 72, c)
        for j in range(48):
            D = radial(j * math.pi / 24)
            k.box(c + D * (RB + 0.08) + X * b, (0.10, 0.07, 0.05), "Metal", Matrix((X, D.cross(X), D)).transposed(), 0.01)
    k.lathe([(33.6, RB + 0.014), (33.6, RB + 0.02), (34.6, RB + 0.02), (34.6, RB + 0.014)], "Orange", 72, c)
    # forward skirt, frustum with separation motors, ogive nose
    corrugated(k, 37.4, 40.0, RB, "White", 60, c)
    nose = [(40.0 + 5.6 * t, RB * math.sqrt(max(0, 1 - t ** 1.9)) + 0.0) for t in [i / 16 for i in range(17)]]
    k.lathe([(x, max(r, 0.02)) for x, r in nose], "White", 72, c, tint=0.6)
    for i in range(4):
        D = radial(i * 0.35 - 0.52 + (0 if s > 0 else math.pi))
        k.can(c + D * (RB + 0.12) + X * 40.4, c + D * (RB * 0.86) + X * 42.1, 0.17, "Grey", 14)
        k.can(c + D * (RB + 0.28) + X * 4.4, c + D * (RB + 0.18) + X * 6.4, 0.17, "Grey", 14)
    # systems tunnel, attachments
    for a in (math.pi / 2, -math.pi / 2):
        D, T = radial(a), radial(a + math.pi / 2)
        for j in range(14):
            k.box(c + D * (RB + 0.09) + X * (5.9 + j * 2.5), (2.44, 0.34, 0.18), "White" if j % 5 else "Grey", Matrix((X, T, D)).transposed(), 0.04)
    k.lathe([(6.7, RB), (6.75, RB + 0.12), (7.25, RB + 0.12), (7.3, RB)], "Metal", 72, c)
    k.can(c - Z * s * (RB - 0.1) + X * 38.8, c - Z * s * (RB + 0.35) + X * 38.8, 0.28, "Metal", 18)
    return k


def upper_stage():
    k = Kit("Stage2", 23)
    nozzle(k, (0, 0, 0), 48.6, 1.35, 3.3, "Metal", 64, 4)
    k.lathe([(53.6, 0.02), (53.8, 2.2), (54.2, R - 0.05), (54.2, R)], "Foil", 72)
    for i in range(6):
        D = radial(i * math.pi / 3 + 0.4)
        k.can(D * 2.5 + X * 52.6, D * 2.5 + X * 53.9, 0.42, "Foil" if i % 2 else "Metal", 18)
        k.pipe([D * 0.8 + X * 52.2, D * 2.2 + X * 53.0, D * 2.6 + X * 54.0], 0.07, "Copper", 6)
    corrugated(k, 54.2, 56.4, R, "White", 90)
    S = skin(k, 56.4, 70.6, R, mat="White", rows=4.75)
    k.lathe([(69.4, R + 0.024), (69.4, R + 0.032), (70.2, R + 0.032), (70.2, R + 0.024)], "Orange", 120)
    for a in (0.35, 0.35 + math.pi):
        D, T = radial(a), radial(a + math.pi / 2)
        for j in range(6):
            k.box(D * (R + 0.1) + X * (55.6 + j * 2.45), (2.4, 0.36, 0.2), "White", Matrix((X, T, D)).transposed(), 0.05)
    for i in range(4):   # attitude thruster pods
        D = radial(i * math.pi / 2 + 0.1)
        T = D.cross(X)
        k.box(D * (R + 0.16) + X * 56.6, (1.3, 0.8, 0.4), "Grey", Matrix((X, T, D)).transposed(), 0.08)
        for d in (T, -T, -X):
            k.lathe([(0, 0.06), (0.22, 0.13), (0.22, 0.1), (0.02, 0.03)], "Metal", 12, D * (R + 0.25) + X * 56.6 + d * 0.42, frame_to(d))
    # spacecraft adapter, and the inside of its forward ring seen once the craft has left
    skin(k, 70.6, 74.4, R, 2.62, "White", 3.8, 12)
    k.lathe([(74.4, 2.62), (74.4, 2.4), (72.4, 2.2), (72.0, 0.02)], "Dark", 72)
    return k


def spacecraft():
    k = Kit("Spacecraft", 24)
    # service module: solar cells and radiators round the trunk, engine aft
    nozzle(k, (0, 0, 0), 72.7, 0.55, 1.05, "Metal", 40, 3)
    k.lathe([(74.6, 0.02), (74.6, 2.5), (74.75, 2.56)], "Foil", 72)
    for i in range(8):
        D = radial(i * math.pi / 4 + 0.2)
        k.can(D * 1.75 + X * 73.9, D * 1.75 + X * 74.6, 0.34, "Foil" if i % 2 else "Metal", 18)
    S = tube(74.7, 2.5, 79.3, 2.5)
    S.step = S.round / 96
    k.lathe([(74.7, 2.5), (79.3, 2.5)], "Dark", 96)
    for i in range(12):
        u0, u1 = S.round * i / 12 + 0.03, S.round * (i + 1) / 12 - 0.03
        if i % 3 == 2:
            k.slab(S, u0, u1, 0.1, 4.5, 0.05, "Radiator", 0.015)
        else:
            for q in range(4):
                k.slab(S, u0, u1, 0.1 + q * 1.1, 1.14 + q * 1.1, 0.04, "Black" if i % 3 else "White", 0.012)
    k.lathe([(79.3, 2.5), (79.35, 2.62), (79.75, 2.62), (79.8, 2.5)], "Metal", 96)
    for i in range(4):
        D = radial(i * math.pi / 2 + math.pi / 4)
        T = D.cross(X)
        k.box(D * 2.62 + X * 78.6, (1.0, 0.7, 0.3), "Grey", Matrix((X, T, D)).transposed(), 0.05)
        for d in (X, -X, T, -T):
            k.lathe([(0, 0.05), (0.2, 0.12), (0.2, 0.09), (0.02, 0.03)], "Metal", 12, D * 2.72 + X * 78.6 + d * 0.38, frame_to(d))
    # capsule: heat shield, tiled cone, windows, hatch, docking ring
    k.lathe([(79.75, 2.45), (79.9, 2.56), (80.05, 2.58), (80.2, 2.52)], "Dark", 96)
    S = skin(k, 80.2, 83.5, 2.5, 1.18, "White", 0.85, 16)
    for a in (0.0, 0.62, -0.62, math.pi, math.pi + 0.62, math.pi - 0.62):
        u, v = -a * 1.84, 2.05
        k.slab(S, u - 0.34, u + 0.34, v - 0.34, v + 0.34, 0.05, "Dark", 0.02, base=0.0)
        k.slab(S, u - 0.24, u + 0.24, v - 0.24, v + 0.24, 0.056, "Black", 0.005, base=0.04, tint=1.0)
    hatch(k, S, -math.pi / 2 * 1.84, 1.6, 0.95, 1.15)
    k.text_round("GARUDA", S, math.pi / 2 * 1.84, 1.1, 0.42, "Black", False, 0.035)
    for i in range(8):
        D = radial(i * math.pi / 4 + 0.39)
        k.can(D * 2.12 + X * 81.0, D * 2.26 + X * 81.06, 0.1, "Dark", 12)
    k.lathe([(83.5, 1.18), (83.6, 1.1), (83.75, 0.86), (84.15, 0.86), (84.2, 0.8), (84.2, 0.62), (83.9, 0.6), (83.9, 0.01)], "Metal", 64)
    for i in range(3):   # docking petals
        D = radial(i * 2.094)
        k.box(D * 0.66 + X * 84.3, (0.34, 0.34, 0.05), "Metal", Matrix((X, D.cross(X), D)).transposed(), 0.01)
    return k


def escape():
    k = Kit("Escape", 25)
    # boost protective cover over the capsule, then the tower and its motors
    k.lathe([(79.9, 2.68), (80.2, 2.66), (83.7, 1.3), (84.5, 0.98), (84.9, 0.92)], "White", 96, tint=0.55)
    S = tube(80.2, 2.66, 83.7, 1.3)
    S.step = S.round / 96
    for i in range(12):
        k.slab(S, S.round * i / 12 + 0.01, S.round * (i + 1) / 12 - 0.01, 0.06, S.length - 0.06, 0.03, "White", 0.01)
    for i in range(4):
        a, b = radial(i * math.pi / 2 + 0.785), radial((i + 1) * math.pi / 2 + 0.785)
        k.pipe([a * 0.95 + X * 84.6, a * 0.55 + X * 87.4], 0.07, "Red", 10)
        k.pipe([a * 0.95 + X * 84.7, b * 0.75 + X * 86.0, a * 0.57 + X * 87.3], 0.045, "Red", 8)
        k.lathe([(0, 0.13), (0.55, 0.27), (0.55, 0.23), (0.05, 0.08)], "Dark", 18, a * 0.5 + X * 87.7, frame_to(a * 0.55 - X))
    k.lathe([(87.3, 0.02), (87.3, 0.6), (87.9, 0.62), (88.1, 0.5), (92.6, 0.5), (92.75, 0.56), (93.3, 0.56), (93.4, 0.48), (95.0, 0.44), (96.2, 0.2), (96.4, 0.06), (97.1, 0.03), (97.1, 0.001)], "White", 48, tint=0.6)
    for x in (88.6, 90.4, 92.2):
        k.lathe([(x, 0.505), (x, 0.55), (x + 0.12, 0.55), (x + 0.12, 0.505)], "Grey", 48)
    k.lathe([(94.0, 0.47), (94.0, 0.475), (94.5, 0.465), (94.5, 0.455)], "Orange", 48)
    return k


# ------------------------------------------------------------------ launch complex (z up from the start)

def lattice(k, x, y, z0, z1, half, cell, mat="Red", chord=0.45, lace=0.2):
    k.truss((x, y, z0), (x, y, z1), half * math.sqrt(2), cell, chord, lace, mat)


def arm(k, z, x0, x1, w=1.6, mat="Red", house=False):
    """Swing arm from the tower toward the vehicle (tower on +X)."""
    k.truss((x0, 0, z), (x1, 0, z), w, 2.4, 0.22, 0.12, mat)
    k.box(((x0 + x1) / 2, 0, z - w * 0.72), (x0 - x1, w * 1.4, 0.12), "Dark")
    for s in (-1, 1):
        k.pipe([(x0, s * 0.45, z + w * 0.8), (x1 + 0.6, s * 0.45, z + w * 0.8), (x1 + 0.2, s * 0.4, z - 0.3)], 0.17, "Metal", 9)
    if house:
        k.box((x1 + 1.5, 0, z + 0.2), (3.2, 3.4, 3.2), "White", None, 0.12)
        k.box((x1 + 1.5, 0, z + 1.95), (3.6, 3.8, 0.25), "Grey")


def pad():
    k = Kit("LaunchComplex", 31)
    G = flat((0, 0, 0), X, Y)

    # ---- ground: hardstand of poured slabs, roads, trench mouths
    for a, b, c, d in ((-125, -13, -125, 125), (-13, 125, 11, 125), (-13, 125, -125, -11)):
        for i in range(int(math.ceil((b - a) / 11.0))):
            for j in range(int(math.ceil((d - c) / 11.0))):
                x0, y0 = a + i * 11.0, c + j * 11.0
                x1, y1 = min(x0 + 10.94, b), min(y0 + 10.94, d)
                if math.hypot((x0 + x1) / 2, (y0 + y1) / 2) < 122:
                    k.slab(G, x0, x1, y0, y1, 0.12, "Concrete", 0.03, base=-0.4, tint=k.rng.random())
    for s in (-1, 1):   # trench mouth aprons, scorched
        a, b = (14, 122) if s > 0 else (-122, -14)
        for i in range(9):
            x0 = a + (b - a) * i / 9
            k.slab(G, x0, x0 + 11.9, -10.8, 10.8, 0.10, "Dark" if i in ((0, 1, 2) if s > 0 else (6, 7, 8)) else "Concrete", 0.03, base=-0.4, tint=0.4)
        for w in (-11.6, 11.6):
            k.box((s * 42, w, 1.6), (62, 1.2, 3.4), "Concrete", None, 0.15)
    # ---- launch table on two walls; flame deflector wedge beneath
    for w in (-12.5, 12.5):
        k.box((4, w, 4.6), (34, 4.4, 9.2), "Concrete", None, 0.3)
        for i in range(6):
            k.box((-10 + i * 5.6, w + 2.3 * (1 if w > 0 else -1), 4.6), (1.2, 0.6, 9.0), "Concrete", None, 0.1)
    for s in (-1, 1):
        S = flat((0, -10.2 * s, 7.4), Vector((0, s, 0)), Vector((s, 0, -0.80)).normalized())
        if S(0, 0, 1).z < S(0, 0, 0).z:
            S = flat((0, 10.2 * s, 7.4), Vector((0, -s, 0)), Vector((s, 0, -0.80)).normalized())
        k.plate(S, 0, 20.4, 0, 11.6, 3.0, (("Dark", 3), ("Metal", 1)), (0.05, 0.08), 0.05, 0.0, "Dark")
    top = 11.2
    hole = 9.6     # half width of the flame opening (y), 6.2 in x
    for x0, x1, y0, y1 in ((-14, -6.2, -15, 15), (6.2, 32, -15, 15), (-6.2, 6.2, -15, -hole), (-6.2, 6.2, hole, 15)):
        k.box(((x0 + x1) / 2, (y0 + y1) / 2, top - 1.5), (x1 - x0, y1 - y0, 2.6), "Grey", None, 0.12)
        k.plate(flat((x0, y0, top - 0.2), X, Y), 0, x1 - x0, 0, y1 - y0, 3.4, (("Grey", 5), ("Dark", 2), ("Metal", 1)), (0.04, 0.12), 0.05, 0.10)
    for y in (-15.1, 15.1):  # table sides
        S = flat((-14, y, 8.2), X, Z) if y < 0 else flat((32, y, 8.2), -X, Z)
        k.plate(S, 0, 46, 0, 2.6, 2.6, (("Grey", 4), ("Red", 1), ("Dark", 2)), (0.05, 0.2), 0.06, 0.35)
    for i in range(8):       # hold-down posts under the core and boosters
        a = i * math.pi / 4 + math.pi / 8
        p = Vector((math.cos(a) * 4.6, math.sin(a) * 4.6, 0))
        q = Vector((max(-6.4, min(6.4, p.x * 1.5)), p.y * 1.02, 0))
        k.beam(q + Z * (top - 0.4), p + Z * (DECK + 3.4), 0.75, "Metal", 0.08)
        k.box(p + Z * (DECK + 3.5), (0.9, 0.9, 0.8), "Dark", Matrix.Rotation(a, 3, "Z"), 0.08)
    for s in (-1, 1):
        for q in (-1, 1):
            k.beam((q * 6.6, s * (OFF + 1.2), top - 0.4), (q * 2.2, s * OFF, DECK + 2.6), 0.8, "Metal", 0.08)
    for i in range(14):      # water deluge nozzles
        a = i * 2 * math.pi / 14
        p = Vector((math.cos(a) * 9.4, math.sin(a) * 11.6, top))
        k.pipe([p, p + Z * 1.6, p * 0.82 + Z * (2.1 + top * 0.18)], 0.28, "White", 10)
    for y in (-14.2, 14.2):
        k.pipe([(-13, y, top + 0.5), (30, y, top + 0.5), (34, y, top + 0.5), (34, y, 0.6), (75, y * 1.6, 0.6)], 0.45, "White", 12)
    # handrails
    for a, b in (((-14, -15), (32, -15)), ((-14, 15), (32, 15)), ((-14, -15), (-14, 15))):
        for h in (0.55, 1.1):
            k.pipe([(a[0], a[1], top + h), (b[0], b[1], top + h)], 0.035, "Orange", 5)
        n = 16
        for i in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
            k.pipe([(x, y, top), (x, y, top + 1.1)], 0.035, "Orange", 5)

    # ---- service tower on +X
    TX, HT = 22.0, 104.0
    lattice(k, TX, 0, top, top + HT, 4.6, 5.8, "Red", 0.62, 0.34)
    k.box((TX + 1.2, 0, top + HT / 2), (3.2, 3.2, HT), "Grey", None, 0.1)      # lift shaft
    n = int(HT / 5.8)
    for i in range(1, n + 1):
        z = top + i * HT / n
        k.box((TX, 0, z), (10.2, 10.2, 0.16), "Dark", None, 0.02)
        for h in (0.55, 1.1):
            for a, b in (((-5.1, -5.1), (5.1, -5.1)), ((5.1, -5.1), (5.1, 5.1)), ((5.1, 5.1), (-5.1, 5.1)), ((-5.1, 5.1), (-5.1, -5.1))):
                k.pipe([(TX + a[0], a[1], z + h), (TX + b[0], b[1], z + h)], 0.035, "Orange", 5)
        s = 1 if i % 2 else -1                                             # stairs
        k.beam((TX - 3.8 * s, 4.1, z - HT / n + 0.1), (TX + 3.4 * s, 4.1, z), 0.5, "Dark", 0.03)
        for q in range(3):
            if k.rng.random() < 0.6:
                k.box((TX + k.rng.uniform(-3, 3), k.rng.choice((-3.6, 3.0)), z + 0.9), (k.rng.uniform(1, 2.2), 0.9, k.rng.uniform(1, 1.8)), k.rng.choice(("Grey", "White", "Dark")), None, 0.05)
        for y in (-5.25, 5.25):                                             # work lights
            k.box((TX - 5.2, y, z + 2.6), (0.35, 0.6, 0.3), "Window", None, 0.02)
    for i in range(7):       # propellant and gas risers
        y = -3.2 + i * 1.05
        k.pipe([(TX + 5.4, y, 0.6), (TX + 5.4, y, top + HT * (0.35 + 0.09 * (i % 6)))], (0.32, 0.2, 0.14)[i % 3], ("White", "Metal", "Copper")[i % 3], 10)
    tip = top + HT
    k.beam((TX + 4, 0, tip + 3.4), (TX - 13, 0, tip + 3.4), 1.0, "Orange", 0.08)       # hammerhead crane
    k.beam((TX, 0, tip), (TX, 0, tip + 4), 1.6, "Red", 0.08)
    k.pipe([(TX - 12, 0, tip + 3), (TX - 12, 0, tip - 3)], 0.06, "Dark", 5)
    lattice(k, TX, 0, tip, tip + 16, 0.9, 2.2, "Red", 0.2, 0.1)
    k.can((TX, 0, tip + 16), (TX, 0, tip + 32), 0.35, "White", 12, 0.12)               # lightning mast
    # arms: umbilicals and the crew access arm to the capsule hatch
    arm(k, DECK + 23, TX - 5, R + 1.1)
    arm(k, DECK + 45.8, TX - 5, R + 1.1)
    arm(k, DECK + 63, TX - 5, R + 1.1)
    arm(k, DECK + 81.6, TX - 5, 3.3, 1.7, "Red", True)

    # ---- lightning towers and catenary wires
    tops = []
    for a in (0.95, math.pi - 0.95, -math.pi + 0.95, -0.95):
        p = Vector((math.cos(a) * 92, math.sin(a) * 92, 0))
        lattice(k, p.x, p.y, 0, 112, 2.3, 7, "White", 0.42, 0.22)
        k.can(p + Z * 112, p + Z * 142, 0.5, "White", 12, 0.15)
        k.box(p + Z * 0.6, (9, 9, 1.2), "Concrete", None, 0.15)
        tops.append(p + Z * 140)
    for i in range(4):
        a, b = tops[i], tops[(i + 1) % 4]
        k.pipe([a.lerp(b, t / 14) - Z * 14 * 4 * (t / 14) * (1 - t / 14) for t in range(15)], 0.05, "Dark", 4)
    # ---- floodlight masts
    for a in (0.45, 1.5, 2.7, -0.45, -1.5, -2.7):
        p = Vector((math.cos(a) * 68, math.sin(a) * 68, 0))
        lattice(k, p.x, p.y, 0, 30, 0.8, 2.5, "Grey", 0.2, 0.1)
        face = Vector((-p.x, -p.y, 0)).normalized()
        side = face.cross(Z)
        m = Matrix((face, side, face.cross(side))).transposed()
        k.box(p + Z * 32, (0.5, 6, 4), "Dark", m, 0.05)
        for i in range(4):
            for j in range(3):
                k.box(p + Z * (30.8 + j * 1.2) + side * (i - 1.5) * 1.4 + face * 0.3, (0.3, 1.0, 0.85), "Window", m, 0.03)
    # ---- propellant farm: spheres, horizontal tanks, vaporisers, pipe racks
    for c, r, mat in (((-78, 66, 0), 9.5, "White"), ((-52, 82, 0), 7.0, "White"), ((-80, -66, 0), 9.5, "White")):
        c = Vector(c)
        o = c + Z * (r + 3.5)
        k.lathe([(-r * math.cos(t), max(0.01, r * math.sin(t))) for t in [i * math.pi / 20 for i in range(21)]], mat, 56, o, frame_to(Z), 0.6)
        k.lathe([(-0.15, r + 0.02), (-0.15, r + 0.35), (0.15, r + 0.35), (0.15, r + 0.02)], "Grey", 56, o, frame_to(Z))
        for i in range(10):
            d = Vector((math.cos(i * 0.628), math.sin(i * 0.628), 0))
            k.pipe([c + d * r * 0.98, o + d * r * 0.98], 0.32, "White", 10)
            k.pipe([c + d * r * 0.98, o + Vector((math.cos((i + 1) * 0.628), math.sin((i + 1) * 0.628), 0)) * r * 0.98], 0.08, "Grey", 5)
        k.pipe([o + Z * r, o + Z * (r + 2.4)], 0.3, "Metal", 10)
        k.pipe([c + Vector((r * 0.6, 0, 1.2)), Vector((c.x * 0.55, c.y * 0.6, 1.2)), Vector((-14, 14.6 * (1 if c.y > 0 else -1), 1.2)), Vector((-13, 14.6 * (1 if c.y > 0 else -1), top))], 0.42, "White", 10)
    for i in range(5):
        k.can((-52 + i * 7, -96, 3.4), (-52 + i * 7, -76, 3.4), 2.4, "White", 32)
        for y in (-92, -80):
            k.box((-52 + i * 7, y, 0.9), (3.6, 0.8, 1.8), "Concrete", None, 0.08)
    # ---- water tower for the deluge, equipment buildings
    w = Vector((60, 62, 0))
    for i in range(6):
        d = Vector((math.cos(i * 1.047), math.sin(i * 1.047), 0))
        k.beam(w + d * 8, w + d * 5.6 + Z * 46, 0.7, "White", 0.05)
        for z in (15, 30):
            e = Vector((math.cos((i + 1) * 1.047), math.sin((i + 1) * 1.047), 0))
            k.pipe([w + d * (8 - z * 0.052) + Z * z, w + e * (8 - z * 0.052) + Z * z], 0.2, "White", 7)
    k.lathe([(44, 0.1), (45, 3.5), (48, 6.6), (55, 6.8), (58, 5.2), (60, 1.5), (60.3, 0.02)], "White", 48, w, frame_to(Z), 0.6)
    k.can(w, w + Z * 45, 1.1, "White", 20)
    k.pipe([w + Z * 0.8, (44, 30, 0.8), (33, 15.2, 0.8)], 0.9, "White", 14)
    for x, y, a, b, h in ((66, -58, 26, 15, 8), (40, -82, 18, 12, 6), (88, 24, 14, 20, 7), (-104, 8, 12, 22, 6)):
        for s, u, v, L in (((x - a / 2, y - b / 2, 0), X, Z, a), ((x + a / 2, y - b / 2, 0), Y, Z, b), ((x + a / 2, y + b / 2, 0), -X, Z, a), ((x - a / 2, y + b / 2, 0), -Y, Z, b)):
            k.plate(flat(s, u, v), 0, L, 0, h, 4.5, (("White", 5), ("Grey", 2)), (0.05, 0.1), 0.04, 0.12)
        k.plate(flat((x - a / 2, y - b / 2, h), X, Y), 0, a, 0, b, 5.0, (("Grey", 3), ("White", 1)), (0.05, 0.2), 0.05, 0.25)
    # ---- the barrier island it stands on: grass and soil, sandy shore, service road
    def shore(a):
        return 1.0 + 0.10 * math.sin(3 * a + 1.3) + 0.06 * math.sin(7 * a) + 0.035 * math.sin(17 * a + 0.6)
    seg = 120
    radii = (120, 150, 200, 280, 400, 560, 780, 1050, 1400, 1800, 2150, 2300, 2380)
    rows, uvs = [], []
    for r in radii:
        row, ur = [], []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            rr = r * (1 + (shore(a) - 1) * min(1, max(0, (r - 280) / 900)))
            z = 0.32 if r < 2300 else (0.05 if r < 2380 else -3.0)
            if 200 < r < 2300:
                z += 0.8 * (0.5 + 0.5 * math.sin(r * 0.013 + 4 * a) * math.sin(5 * a + r * 0.004))
            p = Vector((math.cos(a) * rr, math.sin(a) * rr, z))
            row.append(p)
            ur.append((p.x / 14.0, p.y / 14.0))
        rows.append(row)
        uvs.append(ur)
    for j in range(len(radii) - 1):
        for i in range(seg):
            q = (i + 1) % seg
            k.face((rows[j][i], rows[j + 1][i], rows[j + 1][q], rows[j][q]), (uvs[j][i], uvs[j + 1][i], uvs[j + 1][q], uvs[j][q]), "Sand" if j >= 10 else "Ground", k.rng.uniform(0.35, 0.65))
    for y, w in ((-9.5, 8), (9.5, 8)):   # twin crawler lanes and centre strip
        for i in range(48):
            k.slab(G, 118 + i * 20, 137.9 + i * 20, y - w / 2, y + w / 2, 1.35, "Concrete", 0.05, base=-0.4, tint=k.rng.random())
    k.slab(G, 118, 1078, -4.6, 4.6, 1.2, "Sand", 0.05, base=-0.4, tint=0.4)
    # ---- casuarina belts and scrub: leaf masses of loose facets, kept clear of the press site
    clumps = [(k.rng.uniform(0, 6.283), 170 + 1700 * k.rng.random() ** 0.8, k.rng.uniform(14, 70)) for _ in range(260)]
    for a, d, size in clumps:
        for _ in range(int(size * 0.32)):
            x = math.cos(a) * d + k.rng.gauss(0, size * 0.6)
            y = math.sin(a) * d + k.rng.gauss(0, size * 0.6)
            dd = math.hypot(x, y)
            if dd < 150 or 330 < dd < 620 or (abs(y) < 30 and x > 0):
                continue
            tall = k.rng.random() < 0.6
            h = k.rng.uniform(6, 12) if tall else k.rng.uniform(1.4, 3.0)
            w = h * (k.rng.uniform(0.18, 0.28) if tall else k.rng.uniform(0.6, 0.9))
            tint = k.rng.random()
            for _ in range(26 if tall else 12):
                t = k.rng.random() ** 0.8
                e = Vector((k.rng.gauss(0, 1), k.rng.gauss(0, 1), k.rng.gauss(0, 1))).normalized()
                c = Vector((x, y, 0.4 + h * (0.12 + 0.88 * t))) + Vector((e.x * w, e.y * w, e.z * h * 0.08)) * (1.05 - 0.75 * t if tall else 1.0 - 0.4 * t) * k.rng.uniform(0.35, 1.0)
                s1 = h * (0.16 if tall else 0.34) * k.rng.uniform(0.6, 1.2)
                u = e.orthogonal().normalized()
                v = e.cross(u)
                q = k.rng.random() * 6.28
                pts = [c + (u * math.cos(q + g) + v * math.sin(q + g)) * s1 + e * s1 * 0.2 * k.rng.random() for g in (0, 2.1, 4.2)]
                k.face(pts, [(k.rng.random(), k.rng.random()) for _ in pts], "Leaf", tint)
            if tall:
                k.lathe([(0.0, h * 0.02), (h * 0.8, h * 0.006)], "Dark", 4, (x, y, 0), frame_to(Z))
    return k


def main():
    hs.reset()
    both = not {"rocket", "pad"} & set(sys.argv)
    if both or "rocket" in sys.argv:
        for name, k in (("Core", core_stage()), ("Booster_L", booster(-1)), ("Booster_R", booster(1)), ("Stage2", upper_stage()),
                        ("Spacecraft", spacecraft()), ("Escape", escape())):
            stand(k)
            k.mats = [{"White": "Shell", "Grey": "ShellGrey", "Black": "ShellBlack", "Orange": "ShellOrange"}.get(m, m) for m in k.mats]
            hs.export(k.build(ao_distance=2.0, samples=16), os.path.join(BASE, "Garuda"), name)
    if both or "pad" in sys.argv:
        hs.export(pad().build(ao_distance=5.0, samples=12), os.path.join(BASE, "LaunchComplex"), "LaunchComplex")
    if "preview" in sys.argv:
        sun = (0.5, -0.7, 0.55)
        lift = Vector((0, 0, DECK if both else 0))
        for o in bpy.context.scene.objects:
            if o.type == "MESH" and o.name != "LaunchComplex":
                o.location = lift
        if both or "rocket" in sys.argv:
            hs.render("Garuda_full", Vector((95, -110, 40)) + lift, Vector((0, 0, 47)) + lift, 42, (900, 1200), 16, sun, 0.5)
            hs.render("Garuda_base", Vector((14, -17, -3)) + lift, Vector((0, 0, 5)) + lift, 30, samples=16, sun=sun, fill=0.5)
            hs.render("Garuda_top", Vector((16, -20, 84)) + lift, Vector((0, 0, 82)) + lift, 35, samples=16, sun=sun, fill=0.5)
        if both or "pad" in sys.argv:
            hs.render("Pad", Vector((-150, -190, 70)), Vector((0, 0, 45)), 30, samples=12, sun=sun, fill=0.5)


main()
print("[rocket] done")
