# Generates the surface maps for exoplanet classes (nobody has seen these worlds: artist's impressions,
# chosen per planet by its real size and temperature - see classify() in Tools/Data/build_sky.py).
#   "C:\Program Files\Blender Foundation\Blender 5.1\5.1\python\bin\python.exe" Tools/Editor/build_exo_textures.py   (any Python with numpy)
# Output: SourceArt/Textures/Exo/*.png (imported by setup_content.py) and
#         Content/Bodies/Terrain/Exo_*_{Height,Ocean}.png (read at runtime by FBodyTerrain, so the
#         ground you land on matches the map seen from orbit).
# See CLAUDE.md "Interstellar".
import concurrent.futures
import os
import struct
import zlib

import numpy as np

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
TEX = os.path.join(ROOT, "SourceArt", "Textures", "Exo")
TERRAIN = os.path.join(ROOT, "Content", "Bodies", "Terrain")
W, H = 2048, 1024


def png(path, a, bits=8):
    a = np.clip(a, 0.0, 1.0)
    if bits == 16:
        data = (a * 65535 + 0.5).astype(">u2")
    else:
        data = (a * 255 + 0.5).astype(np.uint8)
    colour = 2 if a.ndim == 3 else 0
    raw = data.reshape(H, -1).view(np.uint8).reshape(H, -1)
    rows = np.concatenate([np.zeros((H, 1), np.uint8), raw], 1).tobytes()

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, bits, colour, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


lon = (np.arange(W) + 0.5) / W * 2 * np.pi - np.pi
lat = np.pi / 2 - (np.arange(H) + 0.5) / H * np.pi
LAT = np.repeat(lat[:, None], W, 1)
P = np.stack([np.cos(lat)[:, None] * np.cos(lon)[None], np.cos(lat)[:, None] * np.sin(lon)[None], LAT * 0 + np.sin(lat)[:, None]], -1).astype(np.float32)


def noise(p, seed):
    """Value noise on 3D points (seamless on the sphere), 0..1."""
    i = np.floor(p).astype(np.int32)
    f = p - i
    f = f * f * f * (f * (f * 6 - 15) + 10)

    def h(dx, dy, dz):
        n = (i[..., 0] + dx).astype(np.uint32) * np.uint32(374761393) ^ (i[..., 1] + dy).astype(np.uint32) * np.uint32(668265263) \
            ^ (i[..., 2] + dz).astype(np.uint32) * np.uint32(2147483647) ^ np.uint32(seed * 1274126177 & 0xFFFFFFFF)
        n = (n ^ (n >> np.uint32(13))) * np.uint32(1274126177)
        n = (n ^ (n >> np.uint32(16))) * np.uint32(2654435761)
        return ((n ^ (n >> np.uint32(15))) & np.uint32(0xFFFFFF)).astype(np.float32) / 0xFFFFFF
    x, y, z = f[..., 0], f[..., 1], f[..., 2]
    a = h(0, 0, 0) * (1 - x) + h(1, 0, 0) * x
    b = h(0, 1, 0) * (1 - x) + h(1, 1, 0) * x
    c = h(0, 0, 1) * (1 - x) + h(1, 0, 1) * x
    d = h(0, 1, 1) * (1 - x) + h(1, 1, 1) * x
    return (a * (1 - y) + b * y) * (1 - z) + (c * (1 - y) + d * y) * z


def fbm(p, freq, octaves, seed, gain=0.5, ridged=False):
    out, amp, tot = 0, 1.0, 0.0
    for o in range(octaves):
        n = noise(p * freq + o * 19.7, seed + o)
        if ridged:
            n = 1 - np.abs(n * 2 - 1)
            n = n * n
        out = out + n * amp
        tot += amp
        amp *= gain
        freq *= 2.03
    return out / tot


def warp(p, freq, amount, seed):
    return p + amount * (np.stack([fbm(p, freq, 3, seed + k * 7) for k in range(3)], -1) - 0.5)


def ramp(x, stops):
    xs = [s[0] for s in stops]
    return np.stack([np.interp(x, xs, [s[1][k] for s in stops]) for k in range(3)], -1)


def norm01(x):
    lo, hi = np.percentile(x, 0.5), np.percentile(x, 99.5)
    return np.clip((x - lo) / (hi - lo), 0, 1)


def craters(p, count, seed, rmin, rmax):
    """Sum of bowl + rim profiles; radii are angular (rad), power-law distributed."""
    g = np.random.default_rng(seed)
    out = np.zeros((H, W), np.float32)
    for _ in range(count):
        v = g.normal(size=3)
        v /= np.linalg.norm(v)
        r = rmin * (rmax / rmin) ** (g.random() ** 2.5)
        la = np.arcsin(v[2])
        y0, y1 = int((np.pi / 2 - la - 2.2 * r) / np.pi * H), int((np.pi / 2 - la + 2.2 * r) / np.pi * H) + 1
        y0, y1 = max(y0, 0), min(y1, H)
        d = np.arccos(np.clip(p[y0:y1] @ v.astype(np.float32), -1, 1)) / r
        bowl = np.where(d < 1, d * d - 1, 0) * 0.8 + np.exp(-((d - 1.0) / 0.22) ** 2) * 0.45
        out[y0:y1] += bowl * r
    return out


def temperate():
    q = warp(P, 1.6, 0.9, 3)
    height = norm01(fbm(q, 1.7, 9, 11, 0.52) + 0.25 * fbm(q, 5.0, 6, 31, 0.55, ridged=True))
    sea = np.quantile(height, 0.62)
    land = height > sea
    e = np.clip((height - sea) / (1 - sea), 0, 1)
    depth = np.clip((sea - height) / sea, 0, 1)
    wet = fbm(P, 3.0, 5, 71)
    cold = np.clip((np.abs(np.sin(LAT)) - 0.72 + 0.25 * (fbm(P, 6, 4, 91) - 0.5) + 0.25 * e) / 0.1, 0, 1)
    dry = ramp(e, [(0, (0.42, 0.34, 0.22)), (0.3, (0.36, 0.26, 0.17)), (0.7, (0.27, 0.21, 0.17)), (1, (0.55, 0.53, 0.5))])
    # Under a red dwarf's light, dark olive to purple pigments are one guess at plants.
    green = ramp(e, [(0, (0.12, 0.13, 0.07)), (0.4, (0.10, 0.10, 0.06)), (1, (0.3, 0.28, 0.24))])
    k = np.clip((wet - 0.42) / 0.16, 0, 1)[..., None]
    ground = dry * (1 - k) + green * k
    ocean = ramp(depth, [(0, (0.06, 0.17, 0.2)), (0.12, (0.02, 0.07, 0.13)), (1, (0.008, 0.02, 0.055))])
    col = np.where(land[..., None], ground, ocean)
    col = col * (1 - cold[..., None]) + np.array([0.78, 0.82, 0.86]) * cold[..., None]
    col *= (0.86 + 0.28 * fbm(P, 40, 4, 5))[..., None]
    water = np.where(land, 0, 1) * (1 - cold)
    c = warp(P * np.array([1, 1, 1.8], np.float32), 2.2, 1.3, 40)
    clouds = np.clip((fbm(c, 2.6, 8, 51, 0.56) - 0.5) / 0.2, 0, 1) ** 1.2
    yield "Temperate_Day", col
    yield "Temperate_Ocean", water
    yield "Temperate_Clouds", clouds
    # heights: 0 at the coast -> the terrain clamps masked water to sea level
    yield ("Temperate", "Height"), np.where(land, 0.2 + 0.8 * e ** 1.4, 0.2 - 0.2 * depth)
    yield ("Temperate", "Ocean"), water


def desert():
    q = warp(P, 2.0, 0.7, 5)
    ridge = fbm(q, 2.5, 8, 21, 0.55, ridged=True)
    base = fbm(q, 1.4, 6, 12)
    height = norm01(base + 0.5 * ridge + 5.0 * craters(P, 900, 4, 0.006, 0.09))
    t = norm01(0.6 * fbm(q, 3, 6, 61) + 0.4 * height)
    col = ramp(t, [(0, (0.16, 0.08, 0.05)), (0.35, (0.36, 0.19, 0.11)), (0.65, (0.52, 0.33, 0.2)), (1, (0.68, 0.53, 0.38))])
    dunes = fbm(P * np.array([1, 1, 6], np.float32), 14, 4, 81)
    col *= (0.75 + 0.35 * dunes + 0.25 * height)[..., None]
    yield "Desert_Day", col
    yield ("Desert", "Height"), height


def lava():
    q = warp(P, 2.4, 0.8, 9)
    plates = fbm(q, 3.0, 8, 33, 0.55, ridged=True)
    height = norm01(fbm(q, 1.8, 7, 13) + 0.35 * plates)
    crack = np.clip((plates - 0.60) / 0.2, 0, 1) ** 1.5
    sea = np.clip((0.30 - height) / 0.12, 0, 1)
    heat = np.clip(np.maximum(crack * 0.9, sea * (0.55 + 0.6 * fbm(q, 9, 5, 44))), 0, 1)
    rock = ramp(norm01(fbm(q, 8, 6, 3)), [(0, (0.03, 0.026, 0.026)), (0.6, (0.08, 0.066, 0.06)), (1, (0.16, 0.13, 0.115))])
    glow = ramp(heat, [(0, (0, 0, 0)), (0.2, (0.25, 0.02, 0.0)), (0.55, (0.9, 0.2, 0.02)), (1, (1.0, 0.72, 0.28))])
    yield "Lava_Day", np.clip(rock * (1 - heat[..., None]) + glow * 0.8, 0, 1)
    yield "Lava_Night", glow
    yield ("Lava", "Height"), np.clip(height, 0.3, 1)


def ice():
    q = warp(P, 1.5, 1.1, 14)
    crack = fbm(q, 4.5, 7, 15, 0.5, ridged=True)
    height = norm01(fbm(q, 1.6, 7, 16) + 0.25 * crack + 3.0 * craters(P, 260, 8, 0.006, 0.05))
    line = np.clip((crack - 0.66) / 0.12, 0, 1)[..., None]
    col = ramp(norm01(fbm(q, 2.5, 6, 17)), [(0, (0.55, 0.62, 0.68)), (0.5, (0.74, 0.79, 0.83)), (1, (0.9, 0.91, 0.92))])
    col = col * (1 - 0.6 * line) + np.array([0.34, 0.27, 0.24]) * 0.6 * line
    yield "Ice_Day", col * (0.88 + 0.2 * fbm(P, 30, 4, 18))[..., None]
    yield ("Ice", "Height"), height


def giant(name, stops, bands, turbulence, storms, seed, contrast=1.0):
    # Zonal bands sheared by turbulence that stretches along latitude lines.
    s = P * np.array([1, 1, 3.5], np.float32)
    swirl = fbm(warp(s, 2.5, 0.8, seed), 4.0, 7, seed + 1, 0.55) - 0.5
    lat_n = np.sin(LAT) + turbulence * swirl * (0.35 + 0.65 * np.cos(LAT))
    x = lat_n * bands
    prof = np.interp(x, np.linspace(-1.2, 1.2, 90) * bands, np.random.default_rng(seed).random(90))
    streak = fbm(P * np.array([1, 1, 14], np.float32), 3.0, 5, seed + 9)
    t = norm01(prof * 0.75 + 0.5 * (streak - 0.5) + 0.35 * swirl)
    g = np.random.default_rng(seed + 3)
    for _ in range(storms):
        la, lo, r = g.uniform(-0.9, 0.9), g.uniform(-np.pi, np.pi), g.uniform(0.02, 0.09)
        dx = np.angle(np.exp(1j * (lon[None] - lo))) * np.cos(la) / (1.9 * r)
        dy = (LAT - la) / r
        d = np.sqrt(dx * dx + dy * dy)
        spiral = 0.5 + 0.5 * np.sin(d * 7 + np.arctan2(dy, dx) * 2)
        k = np.clip(1.15 - d, 0, 1)
        t = t * (1 - k) + (0.82 * (d < 0.75) + 0.25 * spiral) * k
    t = 0.5 + (t - 0.5) * contrast
    yield name + "_Day", ramp(np.clip(t, 0, 1), stops)


JOBS = [
    temperate, desert, lava, ice,
    lambda: giant("SubNeptune", [(0, (0.24, 0.42, 0.5)), (0.5, (0.42, 0.6, 0.66)), (1, (0.68, 0.78, 0.8))], 5, 0.12, 5, 101, 0.55),
    lambda: giant("ColdGiant", [(0, (0.34, 0.24, 0.17)), (0.35, (0.6, 0.46, 0.33)), (0.7, (0.8, 0.72, 0.6)), (1, (0.92, 0.89, 0.82))], 9, 0.16, 14, 202),
    lambda: giant("WarmGiant", [(0, (0.4, 0.45, 0.5)), (0.4, (0.66, 0.69, 0.7)), (0.75, (0.84, 0.84, 0.82)), (1, (0.95, 0.94, 0.91))], 7, 0.18, 8, 303, 0.8),
    lambda: giant("HotGiant", [(0, (0.03, 0.03, 0.06)), (0.4, (0.09, 0.08, 0.14)), (0.75, (0.24, 0.15, 0.16)), (1, (0.45, 0.26, 0.18))], 4, 0.22, 6, 404),
]


def run(job):
    done = []
    for key, image in job():
        if isinstance(key, tuple):
            png(os.path.join(TERRAIN, "Exo_%s_%s.png" % key), image, 16 if key[1] == "Height" else 8)
            done.append("terrain " + key[0])
        else:
            # Colours are chosen in linear light; PNGs hold sRGB.
            srgb = image if image.ndim == 2 else np.where(image <= 0.0031308, image * 12.92, 1.055 * np.maximum(image, 1e-6) ** (1 / 2.4) - 0.055)
            png(os.path.join(TEX, "Exo_%s.png" % key), srgb)
            done.append(key)
    return done


if __name__ == "__main__":
    os.makedirs(TEX, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for d in pool.map(run, JOBS):
            print("built", ", ".join(d))
