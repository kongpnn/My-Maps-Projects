#!/usr/bin/env python3
"""Build the postcode area files used by the "Postcode areas" layer.

Downloads the 4-digit postcode areas (CBS Postcode4, via PDOK's OGC API, free,
no key) and writes four small GeoJSON files next to index.html:

    Postcode/pc1.json   areas merged by the 1st digit   ("2-")
    Postcode/pc2.json   areas merged by the first 2     ("26-")
    Postcode/pc3.json   areas merged by the first 3     ("261-")
    Postcode/pc4/NN.json  the 4-digit areas themselves  ("2616"), one file
                          per first two digits, loaded only when on screen

Each feature has properties {pc, lx, ly}: the code, and a point well inside
the area where its label goes.

Run it again when CBS publishes a newer year:
    pip install shapely
    python3 tools/build_postcode_layers.py
"""
import json
import os
import sys
import urllib.request

from shapely.geometry import shape, mapping
from shapely.ops import unary_union, polylabel

API = "https://api.pdok.nl/cbs/postcode4/ogc/v1"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Postcode")

# simplify tolerance in degrees (~1 degree = 70-110 km here); coarser for
# the big merged areas, which are only seen zoomed out
TOLERANCE = {1: 0.005, 2: 0.002, 3: 0.001, 4: 0.00015}
DECIMALS = {1: 3, 2: 4, 3: 4, 4: 5}


def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/geo+json, application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def pick_collection():
    cols = get(API + "/collections?f=json")["collections"]
    ids = [c["id"] for c in cols]
    # the newest year first when the API offers several
    cands = sorted([i for i in ids if "postcode" in i.lower()], reverse=True)
    if not cands:
        sys.exit("No postcode collection found, collections are: %s" % ids)
    return cands[0]


def newest_year(collection):
    # the collection holds every year since 2015; use the newest one that has data
    import datetime
    for year in range(datetime.date.today().year, 2014, -1):
        url = "%s/collections/%s/items?f=json&limit=1&jaarcode=%d" % (API, collection, year)
        if get(url).get("features"):
            return year
    sys.exit("No year with postcode areas found")


def fetch_all(collection, year):
    url = "%s/collections/%s/items?f=json&limit=1000&jaarcode=%d" % (API, collection, year)
    feats = []
    while url:
        page = get(url)
        feats.extend(page.get("features", []))
        url = next((l["href"] for l in page.get("links", []) if l.get("rel") == "next"), None)
        print("  %d areas" % len(feats), file=sys.stderr)
    return feats


def code_of(props):
    for k in ("postcode", "postcode4", "pc4", "postcode_4"):
        v = props.get(k)
        if v is not None:
            v = str(v).strip().zfill(4)
            if len(v) == 4 and v.isdigit():
                return v
    return None


def round_coords(obj, nd):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(obj[0], nd), round(obj[1], nd)]
        return [round_coords(o, nd) for o in obj]
    return obj


def label_point(geom):
    part = max(getattr(geom, "geoms", [geom]), key=lambda g: g.area)
    try:
        return polylabel(part, tolerance=0.0002)
    except Exception:
        return part.representative_point()


def build_features(digits, groups):
    feats = []
    for code in sorted(groups):
        geom = unary_union(groups[code]) if len(groups[code]) > 1 else groups[code][0]
        simple = geom.simplify(TOLERANCE[digits], preserve_topology=True)
        if simple.is_empty:
            simple = geom
        pt = label_point(geom)
        props = {"pc": code, "lx": round(pt.x, 5), "ly": round(pt.y, 5)}
        feats.append({
            "type": "Feature",
            "properties": props,
            "geometry": {
                "type": mapping(simple)["type"],
                "coordinates": round_coords(mapping(simple)["coordinates"], DECIMALS[digits]),
            },
        })
    return feats


def bbox_of(feats):
    """[west, south, east, north] around a list of features; pc4/index.json
    holds one per piece, so the page knows which pieces are on screen"""
    xs, ys = [], []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for x in c:
                walk(x)
    for f in feats:
        walk(f["geometry"]["coordinates"])
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def write_file(name, feats):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f, separators=(",", ":"))
    return os.path.getsize(path)


def main():
    os.makedirs(OUT, exist_ok=True)
    col = pick_collection()
    print("collection:", col, file=sys.stderr)
    year = newest_year(col)
    print("year:", year, file=sys.stderr)
    raw = fetch_all(col, year)
    areas = []
    for f in raw:
        code = code_of(f.get("properties") or {})
        if code and f.get("geometry"):
            g = shape(f["geometry"])
            if not g.is_valid:
                g = g.buffer(0)
            areas.append((code, g))
    if not areas:
        sys.exit("No areas with a postcode; first feature properties: %s" % (raw[0].get("properties") if raw else None))
    for digits in (1, 2, 3, 4):
        groups = {}
        for code, g in areas:
            groups.setdefault(code[:digits], []).append(g)
        feats = build_features(digits, groups)
        if digits < 4:
            size = write_file("pc%d.json" % digits, feats)
            print("pc%d.json: %d areas, %d KB" % (digits, len(feats), size // 1024), file=sys.stderr)
        else:
            # the 4-digit areas are split by their first two digits,
            # so the page only downloads the part that is on screen
            parts = {}
            for f in feats:
                parts.setdefault(f["properties"]["pc"][:2], []).append(f)
            total = 0
            index = {}
            for prefix, part in parts.items():
                total += write_file(os.path.join("pc4", prefix + ".json"), part)
                index[prefix] = bbox_of(part)
            with open(os.path.join(OUT, "pc4", "index.json"), "w") as f:
                json.dump(index, f, separators=(",", ":"), sort_keys=True)
            print("pc4/: %d files, %d areas, %d KB in all" % (len(parts), len(feats), total // 1024), file=sys.stderr)


if __name__ == "__main__":
    main()
