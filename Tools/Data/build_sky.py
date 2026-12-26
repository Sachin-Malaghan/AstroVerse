# Turns the raw catalogues (Tools/Data/fetch_catalogs.py) into the runtime files, which are committed:
#   Content/Sky/stars.bin            every star: position (pc, J2000 ecliptic, heliocentric), M_V, temperature
#   Content/Sky/star_names.csv       names, designations, constellation, spectral type
#   Content/Sky/constellations.csv   figures as polylines of star indices (so they deform as you travel)
#   Content/Sky/messier.csv          Messier objects (J2000 ecliptic direction, type, magnitude, size)
#   Content/Bodies/DataTables/DT_StarSystems.csv, DT_Exoplanets.csv
# Star indices are positions in stars.bin; the Sun is index 0.
#   python Tools/Data/build_sky.py
# Derived from HYG (CC BY-SA 4.0), so stars.bin and star_names.csv are CC BY-SA 4.0 too (Content/Sky/LICENSE.md).
# See CLAUDE.md "Interstellar".
import csv
import gzip
import hashlib
import json
import math
import os
import re
import struct

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(ROOT, "SourceArt", "Catalogs")
SKY = os.path.join(ROOT, "Content", "Sky")
TABLES = os.path.join(ROOT, "Content", "Bodies", "DataTables")
os.makedirs(SKY, exist_ok=True)

EPS = math.radians(23.4392911)  # J2000 obliquity (AstroConstants::ObliquityJ2000Rad)
UNKNOWN_DISTANCE_PC = 2000.0    # HYG marks missing parallaxes as 100000 pc
LSUN_W, RSUN_KM, TSUN = 3.828e26, 695700.0, 5772.0
GM_EARTH, R_EARTH, GM_SUN = 398600.4418, 6371.0, 132712440018.0


def fnum(s, default=None):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def eq_to_ecl(v):
    x, y, z = v
    return (x, y * math.cos(EPS) + z * math.sin(EPS), -y * math.sin(EPS) + z * math.cos(EPS))


def ecl_to_eq(v):
    x, y, z = v
    return (x, y * math.cos(EPS) - z * math.sin(EPS), y * math.sin(EPS) + z * math.cos(EPS))


def radec(ra_deg, dec_deg, d=1.0):
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    return (d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec))


def norm(v):
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


SPECTRAL_T = {"O": 35000, "B": 17000, "A": 8800, "F": 6700, "G": 5700, "K": 4600, "M": 3200, "D": 12000}


def temperature(ci, spect):
    if ci is not None and -0.4 <= ci <= 2.5:
        # Ballesteros (2012), black-body fit to B-V; the cool end runs hot for M dwarfs.
        t = 4600.0 * (1.0 / (0.92 * ci + 1.7) + 1.0 / (0.92 * ci + 0.62))
        return min(max(t, 2400.0), 40000.0)
    m = re.search(r"[OBAFGKMD]", spect or "")
    return float(SPECTRAL_T[m.group(0)]) if m else 5000.0


def bolometric_correction(t):
    """V-band bolometric correction, interpolated (Pecaut & Mamajek 2013, rounded)."""
    table = [(2400, -5.0), (2700, -4.2), (3000, -3.1), (3300, -2.2), (3700, -1.4), (4200, -0.9), (5000, -0.3),
             (5772, -0.08), (7000, 0.0), (9000, -0.1), (12000, -0.6), (20000, -2.0), (35000, -3.3), (45000, -4.0)]
    if t <= table[0][0]:
        return table[0][1]
    for (t0, b0), (t1, b1) in zip(table, table[1:]):
        if t <= t1:
            return b0 + (b1 - b0) * (t - t0) / (t1 - t0)
    return table[-1][1]


# ------------------------------------------------------------------ stars

GREEK = {"Alp": "Alpha", "Bet": "Beta", "Gam": "Gamma", "Del": "Delta", "Eps": "Epsilon", "Zet": "Zeta", "Eta": "Eta",
         "The": "Theta", "Iot": "Iota", "Kap": "Kappa", "Lam": "Lambda", "Mu": "Mu", "Nu": "Nu", "Xi": "Xi", "Omi": "Omicron",
         "Pi": "Pi", "Rho": "Rho", "Sig": "Sigma", "Tau": "Tau", "Ups": "Upsilon", "Phi": "Phi", "Chi": "Chi", "Psi": "Psi",
         "Ome": "Omega"}

with gzip.open(os.path.join(SRC, "hygdata_v40.csv.gz"), "rt", encoding="utf-8") as f:
    hyg = list(csv.DictReader(f))

stars, names, by_hip = [], [], {}
for r in hyg:
    v = tuple(float(r[k]) for k in "xyz")
    d = float(r["dist"])
    mag, absmag = float(r["mag"]), float(r["absmag"])
    known = 0.0 < d < 99999.0
    if r["proper"] == "Sol":
        v, absmag, t, known = (0.0, 0.0, 0.0), 4.83, TSUN, True
    else:
        if not known:
            v = tuple(c * UNKNOWN_DISTANCE_PC for c in norm(radec(float(r["ra"]) * 15.0, float(r["dec"]))))
            absmag = mag - 5.0 * math.log10(UNKNOWN_DISTANCE_PC / 10.0)
        t = temperature(fnum(r["ci"]), r["spect"])
    index = len(stars)
    stars.append((*eq_to_ecl(v), absmag, t))
    if r["hip"]:
        by_hip[int(r["hip"])] = index
    bayer = r["bayer"].split("-")[0]
    greek = GREEK.get(bayer, "")
    designation = ("%s %s" % (greek, r["con"]) if greek else "%s %s" % (r["flam"], r["con"]) if r["flam"] else r["gl"].strip())
    if not designation and (r["proper"] or mag < 9.0):
        designation = "HIP " + r["hip"] if r["hip"] else ("HD " + r["hd"] if r["hd"] else "")
    if r["proper"] or designation:
        names.append([index, r["proper"], designation, r["con"], r["spect"].strip(), int(known)])
assert hyg[0]["proper"] == "Sol"

# ------------------------------------------------------------------ star systems with confirmed planets

with open(os.path.join(SRC, "exoplanets_15pc.csv"), encoding="utf-8") as f:
    planets = list(csv.DictReader(f))
hosts = {}
for p in planets:
    hosts.setdefault(p["hostname"], []).append(p)

NICE = {"Proxima Cen": "Proxima Centauri", "Barnard's star": "Barnard's Star", "eps Eri": "Epsilon Eridani", "tau Cet": "Tau Ceti",
        "eps Ind A": "Epsilon Indi A", "Kapteyn": "Kapteyn's Star", "61 Vir": "61 Virginis", "55 Cnc": "55 Cancri",
        "ups And": "Upsilon Andromedae", "bet Pic": "Beta Pictoris"}
# Shown first in the destination picker, with one line on why you would go.
FEATURED = {
    "Proxima Cen": "The nearest star to the Sun. Its planet b orbits in the zone where water could be liquid, but the star flares often.",
    "Barnard's star": "The fastest-moving star in our sky, with four small worlds confirmed in 2024 and 2025, all too hot for life.",
    "eps Eri": "A young Sun-like star with a dusty debris disc and a cold giant planet.",
    "Ross 128": "A calm red dwarf whose planet b receives about 1.4 times Earth's sunlight.",
    "tau Cet": "The nearest single star like the Sun. Its planets are still being checked by astronomers.",
    "Teegarden's Star": "A tiny, very old and quiet red dwarf with Earth-mass planets.",
    "TRAPPIST-1": "Seven rocky planets packed closer to their star than Mercury is to the Sun. From one, the others look like moons.",
    "55 Cnc": "A Sun-like star with five known planets, including a super-Earth so hot its surface may be molten.",
    "GJ 1061": "Three near Earth-mass planets around one of the smallest nearby stars.",
    "Wolf 1061": "A super-Earth sits near the inner edge of this red dwarf's habitable zone.",
}


def ident(s):
    return re.sub(r"[^A-Za-z0-9]", "", s.replace("+", "p"))


def stable(s):
    """Deterministic 0..1 from a string: orbital phases and sky orientation that nobody has measured."""
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def classify(radius, teq):
    if radius >= 6.0:
        return "ExoHotGiant" if teq > 900.0 else "ExoWarmGiant" if teq > 250.0 else "ExoColdGiant"
    if radius >= 1.8:
        return "ExoSubNeptune"
    if teq > 900.0:
        return "ExoLava"
    if teq > 335.0:
        return "ExoDesert"
    return "ExoTemperate" if teq > 195.0 else "ExoIce"


def f(x, n=6):
    return ("%." + str(n) + "f") % x


systems_out, planets_out, matched = [], [], 0
for host, plist in hosts.items():
    p0 = plist[0]
    d = float(p0["sy_dist"])
    pos = radec(float(p0["ra"]), float(p0["dec"]), d)
    teff = fnum(p0["st_teff"], 3500.0)
    rad = fnum(p0["st_rad"])
    lum = fnum(p0["st_lum"])
    mass = fnum(p0["st_mass"])
    L = 10.0 ** lum if lum is not None else (rad or 0.3) ** 2 * (teff / TSUN) ** 4
    if rad is None:
        rad = math.sqrt(L) * (TSUN / teff) ** 2
    if mass is None:
        mass = L ** 0.25 if L > 0.03 else 0.5 * L ** 0.25 + 0.08
    m = re.search(r"(\d+)", p0["hip_name"] or "")
    index = by_hip.get(int(m.group(1))) if m else None
    ecl = eq_to_ecl(pos)
    if index is None:
        # Not in Hipparcos: look for the same star by position, else add it to the sky.
        u = norm(ecl)
        for i, s in enumerate(stars):
            sd = math.sqrt(s[0] ** 2 + s[1] ** 2 + s[2] ** 2)
            if abs(sd - d) < 0.15 * d and sd > 0 and dot(u, (s[0] / sd, s[1] / sd, s[2] / sd)) > math.cos(math.radians(0.12)):
                index = i
                break
    if index is None:
        index = len(stars)
        stars.append((*ecl, 4.74 - 2.5 * math.log10(L) - bolometric_correction(teff), teff))
        names.append([index, "", host, "", (p0["st_spectype"] or "").strip(), 1])
    else:
        matched += 1
        # The archive's temperature is measured; B-V is only a proxy.
        # One position for the star and its system, so it is not drawn beside itself on arrival.
        old = math.sqrt(sum(c * c for c in stars[index][:3]))
        absmag = stars[index][3] + 5.0 * math.log10(old / d)   # same apparent magnitude
        stars[index] = (*ecl, absmag, teff)
    sid = ident(host)
    title = NICE.get(host, host)
    systems_out.append([sid, title, index, f(ecl[0], 7), f(ecl[1], 7), f(ecl[2], 7), f(teff, 0), f(rad, 5), f(mass, 5), "%.6e" % L,
                        (p0["st_spectype"] or "").strip(), "True" if host in FEATURED else "False", FEATURED.get(host, ""),
                        "NASA Exoplanet Archive (pscomppars)"])

    # Orbital plane: the measured inclination is against the sky plane; the position angle is unknown,
    # so one per system is made up (the planets are assumed coplanar in that respect).
    to_us = norm(tuple(-c for c in ecl))
    a = norm(cross(to_us, (0.0, 0.0, 1.0)))
    b = cross(to_us, a)
    pa = stable(sid + "pa") * 2.0 * math.pi
    side = tuple(math.cos(pa) * p + math.sin(pa) * q for p, q in zip(a, b))
    for p in plist:
        letter = p["pl_name"].split()[-1]
        period = fnum(p["pl_orbper"])
        sma = fnum(p["pl_orbsmax"]) or (mass * ((period or 365.25) / 365.25) ** 2) ** (1.0 / 3.0)
        if period is None:
            period = 365.25 * math.sqrt(sma ** 3 / mass)
        ecc = min(max(fnum(p["pl_orbeccen"], 0.0), 0.0), 0.8)
        inc = math.radians(fnum(p["pl_orbincl"], 60.0))
        n = tuple(math.cos(inc) * p_ + math.sin(inc) * q for p_, q in zip(to_us, side))
        inc_ecl = math.degrees(math.acos(max(-1.0, min(1.0, n[2]))))
        node = math.degrees(math.atan2(n[0], -n[1])) % 360.0
        n_eq = ecl_to_eq(n)
        pole_ra = math.degrees(math.atan2(n_eq[1], n_eq[0])) % 360.0
        pole_dec = math.degrees(math.asin(max(-1.0, min(1.0, n_eq[2]))))
        radius = fnum(p["pl_rade"], 1.0)
        pmass = fnum(p["pl_bmasse"], radius ** 3.0)
        teq = fnum(p["pl_eqt"]) or 278.6 * L ** 0.25 / math.sqrt(sma) * 0.7 ** 0.25
        peri = fnum(p["pl_orblper"], 0.0)
        phase = stable(p["pl_name"]) * 360.0
        locked = period < 80.0
        rate = 360.0 / period if locked else 360.0 / (0.4 + stable(p["pl_name"] + "rot"))
        kind = classify(radius, teq)
        sini = "minimum mass (m sin i)" if "Msini" in (p["pl_bmassprov"] or "") else "mass " + (p["pl_bmassprov"] or "estimated").lower()
        planets_out.append([sid + "_" + letter, sid, title + " " + letter, f(pmass * GM_EARTH, 3), f(radius * R_EARTH, 2), f(sma, 7), f(ecc, 4),
                            f(inc_ecl, 4), f(node, 4), f((node + peri) % 360.0, 4), f((node + peri + phase) % 360.0, 4),
                            f(pole_ra, 4), f(pole_dec, 4), f(rate, 6), f(period, 6), f(teq, 1), f(fnum(p["pl_insol"]) or L / sma ** 2, 4),
                            kind, "True" if locked else "False", p["disc_year"], p["discoverymethod"],
                            "NASA Exoplanet Archive; %s. Appearance and orbital phase are an artist's impression." % sini])


def table(name, header, rows):
    with open(os.path.join(TABLES, name), "w", encoding="utf-8", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


table("DT_StarSystems.csv",
      ["Name", "DisplayName", "StarIndex", "XPc", "YPc", "ZPc", "TemperatureK", "RadiusSun", "MassSun", "LuminositySun", "SpectralType",
       "bFeatured", "Summary", "Notes"], systems_out)
table("DT_Exoplanets.csv",
      ["Name", "System", "DisplayName", "GMKm3PerS2", "RadiusKm", "SemiMajorAxisAU", "Eccentricity", "InclinationDeg", "LongAscendingNodeDeg",
       "LongPeriapsisDeg", "MeanLongitudeDeg", "PoleRADeg", "PoleDecDeg", "RotationRateDegPerDay", "PeriodDays", "EquilibriumTemperatureK",
       "InsolationEarth", "AppearanceClass", "bTidallyLocked", "DiscoveryYear", "DiscoveryMethod", "Notes"], planets_out)

# ------------------------------------------------------------------ constellations: snap each vertex to its star

directions = []
for i, s in enumerate(stars):
    d = math.sqrt(s[0] ** 2 + s[1] ** 2 + s[2] ** 2)
    if d > 0:
        mag = s[3] + 5.0 * math.log10(d / 10.0)
        if mag < 6.6:
            directions.append((i, s[0] / d, s[1] / d, s[2] / d, mag))


def snap(ra, dec):
    u = eq_to_ecl(radec(ra, dec))
    best, score = None, 1e9
    for i, x, y, z, mag in directions:
        c = u[0] * x + u[1] * y + u[2] * z
        if c > 0.9998:                       # 1.1 deg
            sep = math.degrees(math.acos(min(1.0, c)))
            sc = sep * 4.0 + mag * 0.12      # nearest, preferring the brighter of close pairs
            if sc < score:
                best, score = i, sc
    return best


with open(os.path.join(SRC, "constellations.json"), encoding="utf-8") as fh:
    con_names = {c["id"]: c["properties"] for c in json.load(fh)["features"]}
with open(os.path.join(SRC, "constellations.lines.json"), encoding="utf-8") as fh:
    lines = json.load(fh)["features"]
missing, rows = 0, []
for c in lines:
    polylines = []
    for line in c["geometry"]["coordinates"]:
        idx = [snap(ra, dec) for ra, dec in line]
        missing += sum(i is None for i in idx)
        idx = [i for i in idx if i is not None]
        if len(idx) > 1:
            polylines.append(" ".join(map(str, idx)))
    info = con_names.get(c["id"], {})
    rows.append([c["id"], info.get("name", c["id"]), info.get("en", ""), "|".join(polylines)])
with open(os.path.join(SKY, "constellations.csv"), "w", encoding="utf-8", newline="") as out:
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Id", "Name", "Meaning", "Lines"])
    w.writerows(rows)

# ------------------------------------------------------------------ Messier objects

KIND = {"snr": "Supernova remnant", "gc": "Globular cluster", "oc": "Open cluster", "en": "Emission nebula", "rn": "Reflection nebula",
        "bn": "Bright nebula", "sfr": "Star-forming region", "pn": "Planetary nebula", "s": "Spiral galaxy", "e": "Elliptical galaxy",
        "s0": "Lenticular galaxy", "sd": "Dwarf spheroidal galaxy", "g": "Galaxy", "i": "Irregular galaxy", "pos": "Star pattern"}
with open(os.path.join(SRC, "messier.json"), encoding="utf-8") as fh, \
     open(os.path.join(SKY, "messier.csv"), "w", encoding="utf-8", newline="") as out:
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Id", "Name", "Kind", "Magnitude", "SizeArcmin", "X", "Y", "Z"])
    for o in json.load(fh)["features"]:
        p = o["properties"]
        u = eq_to_ecl(radec(*o["geometry"]["coordinates"][:2]))
        size = max([fnum(q, 0.0) for q in re.split(r"x", str(p.get("dim", "")))] or [0.0])
        w.writerow([p["name"], p.get("alt") or p.get("desig", ""), KIND.get(p["type"], "Deep-sky object"), p["mag"], size, *(f(c) for c in u)])

# ------------------------------------------------------------------ write the stars

with open(os.path.join(SKY, "stars.bin"), "wb") as out:
    out.write(struct.pack("<4sII", b"ASKY", 1, len(stars)))
    for s in stars:
        out.write(struct.pack("<5f", *s))
with open(os.path.join(SKY, "star_names.csv"), "w", encoding="utf-8", newline="") as out:
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Index", "Name", "Designation", "Con", "Spectral", "bDistanceKnown"])
    w.writerows(names)
with open(os.path.join(SKY, "LICENSE.md"), "w", encoding="utf-8", newline="\n") as out:
    out.write("""# Sky data

`stars.bin` and `star_names.csv` are derived from the HYG Database v4.0 (David Nash, github.com/astronexus/HYG-Database),
licensed **CC BY-SA 4.0**; these derived files are under the same licence. Changes: rotated to the J2000 ecliptic frame, temperatures
computed from B-V, stars without a measured parallax placed at 2000 pc, nearby exoplanet hosts missing from HYG added.

`constellations.csv` and `messier.csv` are derived from d3-celestial (Olaf Frohn, github.com/ofrohn/d3-celestial), BSD-3-Clause.

`../Bodies/DataTables/DT_StarSystems.csv` and `DT_Exoplanets.csv`: this project has made use of the NASA Exoplanet Archive, which is
operated by the California Institute of Technology, under contract with NASA under the Exoplanet Exploration Program.
""")
print("stars %d, named %d, systems %d (%d already in HYG), planets %d, constellations %d (%d vertices without a star)"
      % (len(stars), len(names), len(systems_out), matched, len(planets_out), len(rows), missing))
kinds = {}
for p in planets_out:
    kinds[p[17]] = kinds.get(p[17], 0) + 1
print(kinds)
print("size %.1f MB" % (os.path.getsize(os.path.join(SKY, "stars.bin")) / 1e6))
