# Weathered hull textures for the vehicles, generated with numpy (tileable, 1 repeat = 5 m):
#   "<Blender>\5.1\python\bin\python.exe" Tools/Editor/build_hardware_textures.py
# T_HW_<Set>_D albedo (tinted per material), _N normal (OpenGL, green up), _M R roughness, G metallic, B cavity.
# Sets: Paint (chipped, streaked, fine panel lines and fasteners), Clean (new paint), Ground, Fabric (0.25 m), Metal, Foil, Radiator.
# Output SourceArt/Textures/Hardware/. See CLAUDE.md "Vehicles".
import os
import struct
import zlib

import numpy as np

OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "SourceArt", "Textures", "Hardware"))


def png(name, rgb):
    a = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, _ = a.shape
    f = np.zeros((h, w * 3 + 1), np.uint8)
    raw = a.reshape(h, -1).astype(np.int16)
    f[:, 0] = 1  # "Sub" filter: much smaller files
    f[:, 1:4] = raw[:, :3]
    f[:, 4:] = (raw[:, 3:] - raw[:, :-3]) & 255

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(os.path.join(OUT, name + ".png"), "wb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(f.tobytes(), 6)) + chunk(b"IEND", b""))


def noise(n, cx, cy, octaves, seed, gain=0.5):
    g = np.random.default_rng(seed)
    out, amp, tot = np.zeros((n, n)), 1.0, 0.0
    for o in range(octaves):
        kx, ky = cx << o, cy << o
        if max(kx, ky) > n:
            break
        grid = g.random((ky, kx))

        def axis(k):
            x = np.arange(n) * k / n
            i = x.astype(int)
            f = x - i
            return i, (i + 1) % k, f * f * (3 - 2 * f)
        ix, jx, fx = axis(kx)
        iy, jy, fy = axis(ky)
        fy = fy[:, None]
        out += amp * ((grid[np.ix_(iy, ix)] * (1 - fx) + grid[np.ix_(iy, jx)] * fx) * (1 - fy) + (grid[np.ix_(jy, ix)] * (1 - fx) + grid[np.ix_(jy, jx)] * fx) * fy)
        tot += amp
        amp *= gain
    return out / tot


def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def normal(h, s):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * s
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * s
    l = np.sqrt(dx * dx + dy * dy + 1)
    return np.stack([-dx / l * .5 + .5, dy / l * .5 + .5, 1 / l * .5 + .5], -1)


def layout(n, seed, smallest):
    """Fine panel lines (0..1), fasteners (0..1) and a random value per panel."""
    g = np.random.default_rng(seed)
    line, dots, val = np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n))
    todo = [(0, 0, n, n)]
    q = n // 64
    while todo:
        x, y, w, h = todo.pop()
        if max(w, h) > smallest * g.uniform(1, 2.2):
            if w >= h:
                s = max(q, int(w * g.uniform(.3, .7)) // q * q)
                todo += [(x, y, s, h), (x + s, y, w - s, h)]
            else:
                s = max(q, int(h * g.uniform(.3, .7)) // q * q)
                todo += [(x, y, w, s), (x, y + s, w, h - s)]
            continue
        val[y:y + h, x:x + w] = g.random()
        if g.random() < 0.75:
            line[y:y + h, x:x + 2] = 1
            line[y:y + 2, x:x + w] = 1
        if g.random() < 0.55:
            p = n // 96
            for k in range(x + p, x + w - p // 2, p):
                for yy in (y + p // 2, y + h - p // 2):
                    dots[yy - 1:yy + 2, k - 1:k + 2] = 1
            for k in range(y + p, y + h - p // 2, p):
                for xx in (x + p // 2, x + w - p // 2):
                    dots[k - 1:k + 2, xx - 1:xx + 2] = 1
    return line, dots, val


def scratches(n, count, seed):
    g = np.random.default_rng(seed)
    out = np.zeros((n, n))
    for _ in range(count):
        x, y, a, l = g.random() * n, g.random() * n, g.random() * 6.28, g.integers(20, n // 5)
        t = np.arange(l)
        out[(y + np.sin(a) * t).astype(int) % n, (x + np.cos(a) * t).astype(int) % n] = g.uniform(.3, 1)
    return out


def paint():
    n = 2048
    line, dots, val = layout(n, 3, n // 7)
    big, mid, fine = noise(n, 3, 3, 5, 1), noise(n, 12, 12, 6, 2), noise(n, 128, 128, 4, 3)
    streak = noise(n, 90, 3, 5, 4)                       # grime carried along v
    scr = scratches(n, 260, 5)
    # Paint gone at edges and fasteners, where the noise says so: bare metal shows.
    near = np.clip(sum(np.roll(line, s, ax) for s in (-5, -3, 0, 3, 5) for ax in (0, 1)), 0, 1)
    chip = step(.70, .74, mid + 0.17 * near + 0.05 * dots) * step(.5, .68, big)
    chip = np.maximum(chip, scr * step(.55, .75, big) * .5)
    grime = step(.45, .8, streak * .65 + big * .45) * .30 + step(.5, .9, mid) * .10
    v = 0.93 + (val - .5) * .09 + (fine - .5) * .05 - grime
    v *= 1 - .55 * line - .28 * dots
    a = np.stack([v, v * (.995 - .03 * grime), v * (.985 - .10 * grime)], -1)
    metal = np.stack([.42 + .15 * fine] * 3, -1)
    a = a * (1 - chip[..., None]) + metal * chip[..., None]
    h = -line * 1.0 + dots * .5 - chip * .35 + fine * .12 + mid * .25
    png("T_HW_Paint_D", a)
    png("T_HW_Paint_N", normal(h, 1.3))
    rough = np.clip(.42 + (mid - .5) * .35 + grime * .7 + (fine - .5) * .12 + .15 * line, .2, .95) * (1 - chip) + chip * .35
    png("T_HW_Paint_M", np.stack([rough, chip * .9, 1 - .6 * line - .3 * dots], -1))


def clean():
    """New paint: faint seams, a breath of handling grime, orange-peel sheen."""
    n = 2048
    line, dots, val = layout(n, 17, n // 4)
    big, mid, fine = noise(n, 3, 3, 5, 41), noise(n, 14, 14, 5, 42), noise(n, 200, 200, 3, 43)
    streak = noise(n, 40, 2, 5, 44)
    grime = step(.55, .95, streak * .6 + big * .5) * .16
    v = .95 + (val - .5) * .03 + (fine - .5) * .03 + (mid - .5) * .05 - grime
    v *= 1 - .22 * line - .14 * dots
    png("T_HW_Clean_D", np.stack([v, v * (1 - .02 * grime), v * (1 - .08 * grime)], -1))
    png("T_HW_Clean_N", normal(-line * .6 + dots * .3 + fine * .08 + big * .3, 1.0))
    png("T_HW_Clean_M", np.stack([np.clip(.38 + (mid - .5) * .25 + grime + .1 * line, .2, .9), np.zeros((n, n)), 1 - .4 * line - .2 * dots], -1))


def ground():
    """Coastal ground: tufts of dry and green grass over sandy soil (1 repeat = 5 UV metres)."""
    n = 2048
    big, mid, fine, blade = noise(n, 4, 4, 5, 51), noise(n, 24, 24, 5, 52), noise(n, 256, 256, 3, 53), noise(n, 420, 140, 2, 54)
    grass = step(.42, .56, mid * .6 + big * .4)
    dry = step(.4, .7, noise(n, 9, 9, 5, 55))
    soil = np.stack([.46 + .2 * (fine - .5), .37 + .17 * (fine - .5), .25 + .12 * (fine - .5)], -1)
    green = np.stack([.17 + .13 * dry, .205 + .05 * dry, .075 + .04 * dry], -1) * (.45 + 1.1 * blade[..., None])
    png("T_HW_Ground_D", soil * (1 - grass[..., None]) + green * grass[..., None])
    png("T_HW_Ground_N", normal(grass * (blade * 1.6 + .4) + fine * .3 + mid * .6, 1.4))
    png("T_HW_Ground_M", np.stack([np.full((n, n), .93), np.zeros((n, n)), 1 - .35 * grass * (1 - blade)], -1))


def fabric():
    """Woven suit cloth: a 2/1 twill with ripstop lines, slubs and a little dirt (1 repeat = 0.25 m)."""
    n = 1024
    y, x = np.mgrid[0:n, 0:n]
    c = 128                                      # threads per repeat
    u, v = x * c / n, y * c / n
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    over = ((i + j) % 3) != 0                    # warp on top
    warp, weft = np.sqrt(np.clip(1 - (2 * (u % 1) - 1) ** 2, 0, 1)), np.sqrt(np.clip(1 - (2 * (v % 1) - 1) ** 2, 0, 1))
    g = np.random.default_rng(71)
    tone = np.where(over, g.random(c)[i % c], g.random(c)[j % c])
    h = np.where(over, warp, weft * .85)
    rip = np.maximum(((i % 16) < 2), ((j % 16) < 2)).astype(float)
    big = noise(n, 3, 3, 5, 72)
    val = .80 + .10 * (tone - .5) + .10 * (h - .6) + .018 * rip - .10 * step(.55, .8, big)
    png("T_HW_Fabric_D", np.stack([val, val, val * (.995 - .02 * step(.5, .8, big))], -1))
    png("T_HW_Fabric_N", normal(h * .9 + rip * .22 + (noise(n, 24, 24, 4, 73) - .5) * 3.0, 1.0))
    png("T_HW_Fabric_M", np.stack([np.clip(.86 - .08 * rip + .08 * (big - .5), 0, 1), np.zeros((n, n)), .75 + .25 * h], -1))


def metal():
    n = 2048
    line, dots, val = layout(n, 9, n // 6)
    big, mid, brush = noise(n, 4, 4, 5, 11), noise(n, 16, 16, 5, 12), noise(n, 3, 512, 3, 13)
    scr = scratches(n, 380, 14)
    v = .82 + (val - .5) * .22 + (brush - .5) * .16 + (big - .5) * .3 + scr * .15
    v *= 1 - .5 * line - .25 * dots
    heat = step(.52, .8, big)
    mid = .5 + (mid - .5) * .5
    a = np.stack([v * (1 + .05 * heat), v * (1 - .03 * heat), v * (1 - .14 * heat)], -1)
    png("T_HW_Metal_D", a)
    png("T_HW_Metal_N", normal(-line + dots * .6 + brush * .15 + mid * .25, 1.3))
    rough = np.clip(.36 + (mid - .5) * .5 + (brush - .5) * .15 + .2 * line, .16, .9)
    png("T_HW_Metal_M", np.stack([rough, np.full((n, n), .92), 1 - .6 * line - .3 * dots], -1))


def foil():
    n = 1024
    # Crinkles: ridged noise, creased like real multi-layer insulation, in quilted squares.
    r = sum((1 - np.abs(2 * noise(n, c, c, 2, s) - 1)) ** 2 * w for c, s, w in ((6, 21, .5), (14, 22, .3), (34, 23, .2)))
    y, x = np.mgrid[0:n, 0:n] / n
    quilt = np.minimum(np.abs(((x * 4) % 1) - .5), np.abs(((y * 4) % 1) - .5))
    seam = step(.49, .5, 1 - np.minimum(1, np.minimum(1 - 2 * np.abs(((x * 4) % 1) - .5), 1 - 2 * np.abs(((y * 4) % 1) - .5)) * 12) * .52)
    v = .86 + (r - .5) * .35 - .3 * seam
    png("T_HW_Foil_D", np.stack([v] * 3, -1))
    png("T_HW_Foil_N", normal(r * 2.2 - seam * .4 + quilt * .2, 5.0))
    png("T_HW_Foil_M", np.stack([np.clip(.22 + (1 - r) * .2, .1, .6), np.full((n, n), .97), 1 - .5 * seam], -1))


def radiator():
    n = 1024
    y, x = np.mgrid[0:n, 0:n] / n
    tube_h = np.sqrt(np.clip(1 - ((x * 24) % 1 * 2 - 1) ** 2, 0, 1))
    clamp = (((y * 6) % 1) < .035).astype(float)
    big = noise(n, 4, 4, 5, 31)
    v = .8 + .2 * tube_h + (big - .5) * .35 + clamp * .35
    png("T_HW_Radiator_D", np.stack([v] * 3, -1))
    png("T_HW_Radiator_N", normal(tube_h * 6 + clamp * 3, 1.0))
    png("T_HW_Radiator_M", np.stack([np.clip(.5 + (big - .5) * .4, .3, .8), np.full((n, n), .35), .4 + .6 * tube_h], -1))


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    os.makedirs(OUT, exist_ok=True)
    with ProcessPoolExecutor(7) as pool:
        for job in [pool.submit(f) for f in (paint, clean, ground, fabric, metal, foil, radiator)]:
            job.result()
    for f in sorted(os.listdir(OUT)):
        print("%-24s %.1f MB" % (f, os.path.getsize(os.path.join(OUT, f)) / 1e6))
