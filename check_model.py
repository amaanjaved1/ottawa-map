"""Printability check: python check_model.py stl/*.stl"""
import sys
import trimesh

for path in sys.argv[1:]:
    m = trimesh.load(path)
    nz, z = m.face_normals[:, 2], m.triangles_center[:, 2] - m.bounds[0][2]
    steep = m.area_faces[(nz < -0.72) & (z > .05)].sum()     # flatter than ~45 degrees
    print(path, "| watertight", m.is_watertight, "| bodies", m.body_count,
          "| size", m.extents.round(2), "| cm3", round(m.volume/1000, 1),
          "| steep overhang mm2", round(steep, 2))
