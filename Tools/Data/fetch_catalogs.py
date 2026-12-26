# Downloads the real-sky catalogues into SourceArt/Catalogs/ (~14 MB, git-ignored); then
# Tools/Data/build_sky.py turns them into the compact runtime files that are committed.
#   HYG 4.0 (Hipparcos + Yale + Gliese stars)  CC BY-SA 4.0  github.com/astronexus/HYG-Database
#   Constellation figures, Messier objects     BSD-3-Clause  github.com/ofrohn/d3-celestial
#   Confirmed planets within 15 pc             NASA Exoplanet Archive (pscomppars)
#   python Tools/Data/fetch_catalogs.py
# See CLAUDE.md "Interstellar".
import concurrent.futures
import os
import urllib.parse
import urllib.request

OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "SourceArt", "Catalogs"))
CELESTIAL = "https://raw.githubusercontent.com/ofrohn/d3-celestial/master/data/"
QUERY = ("select pl_name,hostname,hip_name,sy_dist,ra,dec,pl_orbper,pl_orbsmax,pl_orbeccen,pl_orbincl,pl_orblper,"
         "pl_rade,pl_bmasse,pl_bmassprov,pl_eqt,pl_insol,st_teff,st_rad,st_mass,st_lum,st_spectype,disc_year,discoverymethod "
         "from pscomppars where sy_dist < 15 order by sy_dist")
FILES = {
    "hygdata_v40.csv.gz": "https://raw.githubusercontent.com/astronexus/HYG-Database/main/hyg/CURRENT/hygdata_v40.csv.gz",
    "constellations.lines.json": CELESTIAL + "constellations.lines.json",
    "constellations.json": CELESTIAL + "constellations.json",
    "messier.json": CELESTIAL + "messier.json",
    "exoplanets_15pc.csv": "https://exoplanetarchive.ipac.caltech.edu/TAP/sync?"
                           + urllib.parse.urlencode({"query": QUERY, "format": "csv"}),
}


def fetch(item):
    name, url = item
    path = os.path.join(OUT, name)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return "have " + name
    with urllib.request.urlopen(url, timeout=120) as r, open(path + ".part", "wb") as f:
        f.write(r.read())
    os.replace(path + ".part", path)
    return "got  %s  %.2f MB" % (name, os.path.getsize(path) / 1e6)


os.makedirs(OUT, exist_ok=True)
with concurrent.futures.ThreadPoolExecutor() as pool:
    for line in pool.map(fetch, FILES.items()):
        print(line)
