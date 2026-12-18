"""Render the README images: blender -b -P render.py"""
import math
import pathlib
import sys

import bpy
import mathutils

HERE = pathlib.Path(__file__).resolve().parent
(HERE/"images").mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def material(name, rgb, rough=.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    return m


for name, rgb in (("two_color_city", (.80, .74, .64)), ("two_color_caption", (.10, .12, .16))):
    bpy.ops.wm.stl_import(filepath=str(HERE/"stl"/f"{name}.stl"))
    ob = bpy.context.object
    ob.data.materials.clear()
    ob.data.materials.append(material(name, rgb))
bpy.ops.mesh.primitive_plane_add(size=6000, location=(0, 0, -.05))
bpy.context.object.data.materials.append(material("table", (.16, .20, .24), .9))

sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy, sun.data.angle = 3.5, math.radians(4)
sun.rotation_euler = (math.radians(50), 0, math.radians(-50))
scene.collection.objects.link(sun)
scene.world = bpy.data.worlds.new("w")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.75, .85, 1, 1)
scene.world.node_tree.nodes["Background"].inputs[1].default_value = .5

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.clip_end = 5000
scene.collection.objects.link(cam)
scene.camera = cam
scene.render.engine = "CYCLES"
scene.cycles.samples = 12
scene.cycles.use_denoising = True
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 90
scene.view_settings.view_transform = "Standard"


def shot(name, loc, target, size, lens=50, ortho=None):
    cam.location = loc
    cam.rotation_euler = (mathutils.Vector(target) - mathutils.Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO" if ortho else "PERSP"
    cam.data.lens = lens
    if ortho:
        cam.data.ortho_scale = ortho
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(HERE/"images"/name)
    bpy.ops.render.render(write_still=True)


SHOTS = {
    "hero.jpg": ((-70, -330, 270), (0, -8, 0), (1600, 1100), 46),
    "detail.jpg": ((20, -120, 85), (42, -8, 4), (1600, 1000), 40),
    "top.jpg": ((0, -8, 600), (0, -8, 0), (1600, 1280), 50, 262),
}
wanted = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else SHOTS
for n in wanted:
    shot(n, *SHOTS[n])
