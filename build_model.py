"""Build a 3D-printable, frameable relief of central Ottawa and Gatineau with a caption.

OpenStreetMap gives building footprints, water and bridges; Canada's 1 m lidar gives the
real height of every roof. The city is a stack of nested slabs snapped to the print layer
height, so it has no overhangs and needs no supports.
"""
import json, pathlib, re, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import manifold3d as m3
import rasterio
import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from pyproj import Transformer
from rasterio import features
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from scipy import ndimage

# ---- settings you may want to change ----
BOARD_W, BOARD_H = 253.0, 202.0     # mm; drops into an 8x10 in (203x254 mm) frame
BORDER_MM = 10.0                    # top and sides; the frame lip hides about 6 mm of it
MAP_W, MAP_H = 233.0, 166.0         # mm
AREA_W_M = 2240.0                   # metres of city across MAP_W
CENTER_LONLAT = (-75.70574, 45.42507)
CAPTION = "nightly 5k route"
CAPTION_FONT, CAPTION_SIZE_MM, CAPTION_RAISE_MM = "Georgia", 11.0, 1.0
Z_EXAGGERATION = 1.5                # 1.0 = true proportions
BASE_MM = 4.0                       # ground level
WATER_DROP_MM = 2.0                 # the river and canal sit this far below the ground
LAYER_MM = 0.2
MIN_FEATURE_MM = 0.42               # walls thinner than one nozzle line are dropped
MIN_GAP_MM = 0.2                    # slits narrower than this are closed
MIN_HOLE_MM2 = 0.5                  # light wells smaller than this are filled
SMOOTH_M = 5                        # median filter: removes cranes, vents and lidar noise
FLOOR_M = 3.4                       # only for buildings newer than the lidar
BRIDGE_W_M = {"primary": 14, "secondary": 12, "tertiary": 10}   # other bridges: 5 m
PARK_RAISE_MM = 0.4
PIN_HOLE_MM = 1.3                   # sockets for real pins, listed in pins.json
# -----------------------------------------

HERE = pathlib.Path(__file__).parent
S = MAP_W / AREA_W_M
_tr = Transformer.from_crs(4326, 32618, always_xy=True)
CX, CY = _tr.transform(*CENTER_LONLAT)
CLIP = box(-MAP_W/2, -MAP_H/2, MAP_W/2, MAP_H/2)       # map is centred on the origin
_top = MAP_H/2 + BORDER_MM
BOARD = box(-BOARD_W/2, _top - BOARD_H, BOARD_W/2, _top)


def polys(g):
    return [p for p in shapely.get_parts(shapely.make_valid(g)) if p.geom_type == "Polygon"] \
        if g.geom_type != "GeometryCollection" else [q for p in g.geoms for q in polys(p)]


def osm_line(geom):
    x, y = _tr.transform([p["lon"] for p in geom], [p["lat"] for p in geom])
    return np.c_[(np.array(x) - CX) * S, (np.array(y) - CY) * S]


def osm_area(e):
    if e["type"] == "way":
        g = osm_line(e["geometry"])
        return shapely.make_valid(Polygon(g)) if len(g) >= 4 else Polygon()
    rings = {"outer": [], "inner": []}
    for m in e.get("members", []):
        if m["type"] == "way" and m["role"] in rings and len(m.get("geometry", [])) > 1:
            rings[m["role"]].append(LineString(osm_line(m["geometry"])))
    fill = lambda ls: unary_union(list(polygonize(unary_union(ls)))) if ls else Polygon()
    return fill(rings["outer"]).difference(fill(rings["inner"]))


def num(v):
    m = re.match(r"\s*([\d.]+)", v or "")
    return float(m[1]) if m else None


def load_osm():
    out = {}
    for f in (HERE/"data").glob("*.json"):
        for e in json.loads(f.read_text("utf8"))["elements"]:
            out[e["type"], e["id"]] = e     # tiles overlap
    return [e for e in out.values() if e["type"] != "node"]


def load_buildings(elements):
    """[(footprint, fallback height in metres)]"""
    out = []
    for e in elements:
        t = e["tags"]
        if not ("building" in t or "building:part" in t) or t.get("location") == "underground":
            continue
        g = osm_area(e)
        if g.area > 0 and g.intersects(CLIP):
            out.append((g, num(t.get("height")) or (num(t.get("building:levels")) or 3) * FLOOR_M + 1))
    return out


def load_land(elements):
    """Everything that is not water, with the bridges put back on top."""
    water, bridges = [], []
    for e in elements:
        t = e["tags"]
        if t.get("natural") == "water" or t.get("waterway") in ("riverbank", "dock"):
            if not t.get("layer", "0").startswith("-"):
                water.append(osm_area(e))
        elif t.get("man_made") == "bridge":
            bridges.append(osm_area(e))
        elif "bridge" in t and e["type"] == "way":
            w = BRIDGE_W_M.get(t.get("highway"), 5)
            bridges.append(LineString(osm_line(e["geometry"])).buffer(w / 2 * S, cap_style="square"))
    return clean(CLIP.difference(unary_union(water)).union(unary_union(bridges)))


def roof_grid(buildings):
    """Roof height in print layers on a 1 m grid, plus the grid's transform (in model mm)."""
    w, h = round(MAP_W / S) + 20, round(MAP_H / S) + 20
    with rasterio.open(HERE/"data/height.tif") as src:
        z = np.full((h, w), np.nan, "f4")
        reproject(rasterio.band(src, 1), z, dst_transform=from_origin(CX - w / 2, CY + h / 2, 1, 1),
                  dst_crs=32618, dst_nodata=np.nan, resampling=Resampling.nearest)
    z = ndimage.median_filter(np.nan_to_num(z), SMOOTH_M)
    tf = from_origin(-w / 2 * S, h / 2 * S, S, S)
    label = features.rasterize([(g, i + 1) for i, (g, _) in enumerate(buildings)], (h, w), transform=tf)
    ids = np.arange(1, len(buildings) + 1)
    med = np.r_[0, np.nan_to_num(ndimage.median(z, label, ids))]
    fallback = np.r_[0, [b[1] for b in buildings]]
    new = (med < 2.5) & (np.bincount(label.ravel(), minlength=len(med)) > 0)
    new[0] = False
    print("buildings:", len(buildings), "| newer than the lidar:", new.sum())
    # cells next to a wall mix roof and street: copy the nearest interior cell of the same building
    inner = (ndimage.minimum_filter(label, 5) == label) & (ndimage.maximum_filter(label, 5) == label) & (label > 0)
    idx = ndimage.distance_transform_edt(~inner, return_distances=False, return_indices=True)
    same = label[tuple(idx)] == label
    z = np.where(same, z[tuple(idx)], med[label])
    z = np.where(new[label], fallback[label], np.maximum(z, 2.5))
    # carry roofs past the walls, so the exact footprint does the trimming
    idx = ndimage.distance_transform_edt(label == 0, return_distances=False, return_indices=True)
    return np.maximum(1, np.rint(z[tuple(idx)] * S * Z_EXAGGERATION / LAYER_MM)).astype("i4"), tf


def clean(g):
    """Drop unprintable slivers, close slits, fill tiny wells."""
    a, b = MIN_GAP_MM / 2, MIN_FEATURE_MM / 2
    g = g.buffer(a, join_style="mitre").buffer(-a - b, join_style="mitre").buffer(b, join_style="mitre")
    g = g.intersection(CLIP).simplify(.03)
    out = []
    for p in polys(g):
        if p.area > .4:
            out.append(Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area > MIN_HOLE_MM2]))
    return unary_union(out)


def prism(g, z0, z1):
    rings = []
    for p in polys(g):
        p = shapely.geometry.polygon.orient(p)
        rings += [np.array(r.coords)[:-1] for r in (p.exterior, *p.interiors)]
    cs = m3.CrossSection(rings)
    return m3.Manifold.extrude(cs, z1 - z0).translate((0, 0, z0))


def slab(args):
    """Cleaned outline of everything at least n layers tall."""
    n, mask, tf, footprint = args
    shapes = [shapely.geometry.shape(g) for g, _ in features.shapes(mask.astype("u1"), mask, transform=tf)]
    return n, clean(unary_union(shapes).simplify(.12).buffer(0).intersection(footprint))


def levels(buildings):
    grid, tf = roof_grid(buildings)
    footprint = unary_union([g for g, _ in buildings]).intersection(CLIP)
    used = np.unique(grid[features.geometry_mask([footprint], grid.shape, tf, invert=True)])
    with ProcessPoolExecutor(8) as pool:
        out = dict(pool.map(slab, [(int(n), grid >= n, tf, footprint) for n in used]))
    return {n: g for n, g in out.items() if not g.is_empty}


def weld_corners(man):
    """Outlines that touch only along a vertical line are non-manifold: add a 0.3 mm post there."""
    for _ in range(6):
        me = man.to_mesh()
        v, inv = np.unique(me.vert_properties[:, :3].astype("<f4"), axis=0, return_inverse=True)
        f = inv.reshape(-1)[me.tri_verts]
        e, c = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1),
                         axis=0, return_counts=True)
        bad = v[e[c != 2]]
        if not len(bad):
            break
        posts = []
        for a, b in bad:
            x, y = (a + b)[:2] / 2
            x, y = np.clip((x, y), (-MAP_W/2 + .15, -MAP_H/2 + .15), (MAP_W/2 - .15, MAP_H/2 - .15))
            top = max(a[2], b[2]) + (LAYER_MM if abs(a[2] - b[2]) < .01 else 0)
            posts.append(m3.Manifold.cube((.3, .3, float(top) - BASE_MM + .5), True)
                         .translate((float(x), float(y), (float(top) + BASE_MM - .5) / 2)))
        man = m3.Manifold.batch_boolean([man, *posts], m3.OpType.Add)
    print("unwelded corner edges:", len(bad))
    return man


def caption():
    """Outline of the caption, centred in the strip between map and bottom frame lip."""
    tp = TextPath((0, 0), CAPTION, size=CAPTION_SIZE_MM,
                  prop=FontProperties(family=CAPTION_FONT, style="italic"))
    g = Polygon()
    for ring in tp.to_polygons():           # even-odd fill handles the holes in o, e, 0...
        if len(ring) > 3:
            g = g.symmetric_difference(shapely.make_valid(Polygon(ring)))
    g = g.buffer(.08)                       # thicken hairlines to a printable width
    x0, y0, x1, y1 = g.bounds
    strip = (CLIP.bounds[1] + BOARD.bounds[1] + 6) / 2
    return affinity.translate(g, -(x0 + x1) / 2, strip - (y0 + y1) / 2)


def pin_sockets():
    """Blind holes for real pins: pins.json is a list of [lon, lat] (optional, kept out of git)."""
    f = HERE/"pins.json"
    out = []
    for lon, lat in json.loads(f.read_text()) if f.exists() else []:
        x, y = _tr.transform(lon, lat)
        x, y = (x - CX) * S, (y - CY) * S
        assert CLIP.contains(shapely.Point(x, y)), ("pin outside the map", lon, lat)
        print("pin socket at (%.1f, %.1f) mm" % (x, y))
        out.append(m3.Manifold.cylinder(100, PIN_HOLE_MM/2, PIN_HOLE_MM/2, 24).translate((x, y, 1)))
    return out


def write_stl(path, man):
    me = man.to_mesh()
    tri = me.vert_properties[:, :3][me.tri_verts].astype("<f4")
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tri), np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"Ottawa - data (c) OpenStreetMap contributors, NRCan".ljust(80))
        f.write(np.uint32(len(tri)).tobytes())
        f.write(rec.tobytes())
    return len(tri)


def main():
    t0 = time.time()
    elements = load_osm()
    parks = [osm_area(e) for e in elements if e["tags"].get("leisure") in ("park", "garden")]
    lv = levels(load_buildings(elements))
    land = load_land(elements)
    print("levels:", len(lv), "%.0f s" % (time.time() - t0))
    water = BASE_MM - WATER_DROP_MM
    solids = [prism(BOARD, 0, water), prism(BOARD.difference(CLIP).union(land), water - .5, BASE_MM)]
    solids += [prism(g, water - .5, BASE_MM + n * LAYER_MM) for n, g in lv.items()]
    green = clean(unary_union(parks).intersection(land))
    if not green.is_empty:
        solids.append(prism(green, BASE_MM - .5, BASE_MM + PARK_RAISE_MM))
    man = m3.Manifold.batch_boolean(solids, m3.OpType.Add)
    city = weld_corners(man)
    text = prism(caption(), BASE_MM, BASE_MM + CAPTION_RAISE_MM)
    caption_fused = prism(caption(), BASE_MM - .5, BASE_MM + CAPTION_RAISE_MM)
    print("bodies:", len(city.decompose()), "status:", city.status())
    variants = {"stl": city}
    holes = pin_sockets()
    if holes:           # separate, git-ignored copies: the holes would give the places away
        variants["stl/private"] = city - m3.Manifold.batch_boolean(holes, m3.OpType.Add)
    for folder, c in variants.items():
        (HERE/folder).mkdir(parents=True, exist_ok=True)
        for name, body in (("ottawa", c + caption_fused), ("two_color_city", c), ("two_color_caption", text)):
            n = write_stl(HERE/folder/f"{name}.stl", body)
            print(folder, name, n, "triangles, bounds", np.round(body.bounding_box(), 2))
    print("total %.0f s" % (time.time() - t0))


if __name__ == "__main__":
    main()
