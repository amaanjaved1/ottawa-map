"""Download the source data into data/ (cached, safe to re-run if a server drops out).

- data/ground.json, buildings_*.json: OpenStreetMap water, bridges, parks, buildings
- data/height.tif: height above ground, from Canada's 1 m lidar surface and terrain models
"""
import pathlib
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
import requests
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

HERE = pathlib.Path(__file__).parent
UA = {"User-Agent": "city-model-script/1.0"}
SERVERS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
LIDAR = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-mosaic-1m/9_2-mosaic-1m-{}.tif"
SOUTH, WEST, NORTH, EAST = 45.4145, -75.7240, 45.4345, -75.6870
BUILDINGS = 'nwr["building"]({b});nwr["building:part"]({b});'
GROUND = ('nwr["natural"="water"]({b});nwr["waterway"~"riverbank|dock"]({b});'
          'nwr["leisure"~"^(park|garden)$"]({b});nwr["man_made"="bridge"]({b});'
          'way["highway"]["bridge"]({b});way["railway"]["bridge"]({b});')
NX, NY = 3, 2           # buildings come in tiles: small queries get through a busy server


def fetch_osm(name, query, box, splits=0):
    f = HERE/"data"/f"{name}.json"
    if f.exists():
        return True
    text = f"[out:json][timeout:25];({query.format(b='%.5f,%.5f,%.5f,%.5f' % box)});out geom;"
    for k in range(4):
        try:
            r = requests.post(SERVERS[k % 2], data={"data": text}, timeout=70, headers=UA)
            # an overloaded server can return a truncated result with a "remark"
            if r.ok and r.content.rstrip().endswith(b"}") and "remark" not in r.json():
                f.write_bytes(r.content)
                return True
        except requests.RequestException:
            pass
        if splits and k == 1:
            break
        time.sleep(3 * (k + 1))
    if not splits:
        print("FAILED", name)
        return False
    s, w, n, e = box        # still too much for the server: try it in quarters
    y, x = (s + n) / 2, (w + e) / 2
    quarters = (("a", (s, w, y, x)), ("b", (s, x, y, e)), ("c", (y, w, n, x)), ("d", (y, x, n, e)))
    with ThreadPoolExecutor(2) as pool:
        return all(list(pool.map(lambda q: fetch_osm(name + q[0], query, q[1], splits - 1), quarters)))


def read_lidar(kind):
    with rasterio.open(LIDAR.format(kind)) as src:
        win = from_bounds(*transform_bounds(4326, src.crs, WEST, SOUTH, EAST, NORTH), src.transform)
        win = win.round_offsets().round_lengths()
        a = src.read(1, window=win, masked=True).filled(np.nan).astype("f4")
        return a, src.window_transform(win), src.crs


def fetch_lidar():
    f = HERE/"data/height.tif"
    if f.exists():
        return True
    try:
        with ThreadPoolExecutor(2) as pool:
            (dsm, tf, crs), (dtm, _, _) = pool.map(read_lidar, ("dsm", "dtm"))
    except rasterio.errors.RasterioError as e:
        print("FAILED lidar", e)
        return False
    with rasterio.open(f, "w", driver="GTiff", width=dsm.shape[1], height=dsm.shape[0], count=1,
                       dtype="float32", crs=crs, transform=tf, nodata=np.nan, compress="deflate") as dst:
        dst.write(dsm - dtm, 1)
    return True


def main():
    (HERE/"data").mkdir(exist_ok=True)
    dx, dy = (EAST - WEST) / NX, (NORTH - SOUTH) / NY
    jobs = [("ground", GROUND, (SOUTH, WEST, NORTH, EAST), 0)]
    for i in range(NX):
        for j in range(NY):
            s, w = SOUTH + j * dy, WEST + i * dx
            jobs.append((f"buildings_{i}_{j}", BUILDINGS, (s, w, s + dy, w + dx), 1))
    with ThreadPoolExecutor(3) as pool:
        lidar = pool.submit(fetch_lidar)
        ok = list(pool.map(lambda job: fetch_osm(*job), jobs)) + [lidar.result()]
    print("all data ready" if all(ok) else "some downloads failed: run this script again")


if __name__ == "__main__":
    main()
