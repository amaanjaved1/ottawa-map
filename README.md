# ottawa-map

A 3D-printed relief of central Ottawa and Gatineau, made to be framed. It's a keepsake of a nightly 5k run. The companion piece is [madrid-map](https://github.com/amaanjaved1/madrid-map).

![The finished relief, with the caption "nightly 5k route"](images/hero.jpg)

It covers about 2.2 × 1.6 km on both sides of the Ottawa River: Parliament Hill, downtown, the ByWard Market, Hull, and the Alexandra and Portage bridges. Buildings have their real footprints and roof heights measured by lidar. The scale is roughly 1:9600, with heights stretched 1.5×.

Once it's printed, real pins mark the corners of the run, thread traces the loop, and the whole thing goes in a shadow box.

| From above | Parliament Hill up close |
|---|---|
| ![Top view](images/top.jpg) | ![Parliament Hill](images/detail.jpg) |

## Files

| File | Use |
|---|---|
| [`stl/ottawa.stl`](stl/ottawa.stl) | The whole piece, for a single-colour print |
| [`stl/two_color_city.stl`](stl/two_color_city.stl) + [`stl/two_color_caption.stl`](stl/two_color_caption.stl) | The same piece in two parts, so the caption can be a different colour |

## Printing

The piece is 253 × 202 × 21.4 mm and prints flat in one go.

| Setting | Value |
|---|---|
| Nozzle | 0.4 mm |
| Layer height | 0.2 mm (the model's heights are snapped to this) |
| Supports | None needed |
| Infill | 15% |
| Material | Matte PLA in white, cream or light grey shows the shadows best |

**Two colours:** drag both `two_color_*` files into Bambu Studio together, answer **Yes** when it asks whether to load them as a single object with multiple parts, then give the caption its own filament.

## Framing

- **Frame:** an 8 × 10 in (203 × 254 mm) shadow box, landscape. There is a plain 10 mm border for the frame lip to cover.
- **Depth:** look for at least 45 mm (1¾ in) inside, to leave room for pin heads.
- **Pins:** they won't push into solid plastic. Either print sockets for them (below) or drill 1 mm holes by hand, then fix each pin with a drop of super glue.
- **Thread:** wrap it around the pins and let it follow the streets and bridges.

### Printed pin sockets

Create a `pins.json` next to the scripts with a list of `[longitude, latitude]` points, then rebuild. Each point becomes a 1.3 mm hole.

```json
[[-75.69530, 45.42400], [-75.69636, 45.42979]]
```

The versions with holes go to `stl/private/`. Git ignores that folder and `pins.json`, so the places stay private.

## Rebuilding it

```bash
python -m venv .venv
.venv/Scripts/activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python fetch_data.py              # download map data (re-run until it says "all data ready")
python build_model.py             # write the STLs, about 40 s
python check_model.py stl/*.stl   # watertight? any overhangs?
blender -b -P render.py           # optional: redo the images
```

The caption, size, area, font and height exaggeration are all settings at the top of `build_model.py`. If you move the area, update the download box in `fetch_data.py` too. The caption uses Georgia, so set `CAPTION_FONT` to something else if you don't have it.

## How it works

1. Building footprints, water, bridges and parks come from OpenStreetMap.
2. Roof heights come from Canada's 1 m lidar: the surface model minus the bare-ground model. Buildings newer than the lidar use their mapped height or floor count, or 3 floors if neither is mapped.
3. The river and canal sit 2 mm below the streets, and the bridges are added back across them.
4. Details too small for a 0.4 mm nozzle are removed, and tiny gaps are closed.
5. The city is stacked as nested slabs, one per height, so nothing overhangs.

The ground is level (the real Parliament Hill is a cliff above the river), and thin spires are rounded off.

## Data credits

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the ODbL
- Lidar: [HRDEM Mosaic](https://open.canada.ca/data/en/dataset/0fe65119-e96e-4a57-8bfe-9d9245fba06b), Natural Resources Canada. Contains information licensed under the Open Government Licence – Canada
