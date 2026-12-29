# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-only checks for stale, malformed and protected edits plus bulk export."""
import struct
import sys
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import blendlink as bl

bl.register()
scene = bpy.context.scene
obj = bpy.context.object
with TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "blendlink-v1").touch()
    link = bl.Link(tmp, scene)
    graph = bpy.context.evaluated_depsgraph_get()
    link.send(graph)
    def publish(rows, **updates):
        request = dict(version=1, source=link.source, revision=link.revision,
                       changes=rows, token=uuid.uuid4().hex)
        request.update(updates)
        (path / "transforms.json").write_bytes(bl.encode(request))
        return link.receive()

    row = dict(id=obj[bl.KEY], p=[2, 3, 4], q=[0, 0, 0, 1], s=[1, 1, 1])
    assert not publish([row], source=uuid.uuid4().hex)
    assert not publish([row], revision=uuid.uuid4().hex)
    for bad in (row, dict(row, id="bad"), dict(row, id=uuid.uuid4().hex, q=[0]*4),
                dict(row, id=uuid.uuid4().hex, p=["x", 0, 1])):
        try:
            publish([row, bad])
            raise AssertionError("Accepted malformed request")
        except ValueError:
            pass
    assert obj.location.length == 0
    assert publish([dict(row, s=[0, 1, 1])]) and link.rejected == 1
    assert not link.receive(), "Token replay"
    assert publish([dict(row, id=uuid.uuid4().hex)]) and link.rejected == 1
    obj.constraints.new('LIMIT_LOCATION')
    assert publish([row]) and link.rejected == 1
    obj.constraints.clear()
    bpy.ops.object.mode_set(mode='EDIT')
    assert publish([row]) and link.rejected == 1
    bpy.ops.object.mode_set(mode='OBJECT')
    assert obj.location.length == 0
    assert publish([row]) and link.rejected == 0
    assert tuple(obj.location) == (2, 4, 3)

bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20)
mesh = bpy.context.object.data
mesh.materials.append(bpy.data.materials.new("First"))
mesh.materials.append(bpy.data.materials.new("Second"))
for poly in mesh.polygons:
    poly.material_index = poly.index % 2
    poly.use_smooth = poly.index % 3 == 0

def check_bulk():
    buf = bl.geometry(mesh)
    assert len(mesh.loops) > 128
    assert struct.unpack_from("<4sIII", buf) == (b"BLM1", len(mesh.loops), len(mesh.loop_triangles), 2)
    for i, loop in enumerate(mesh.loops):
        x, y, z = mesh.vertices[loop.vertex_index].co
        a, b, c = mesh.corner_normals[i].vector
        u, v = mesh.uv_layers.active.data[i].uv if mesh.uv_layers.active else (0, 0)
        assert struct.unpack_from("<8f", buf, 16 + i*32) == (x, z, y, a, c, b, u, v)
    for i, tri in enumerate(mesh.loop_triangles):
        a, b, c = tri.loops
        assert struct.unpack_from("<4I", buf, 16 + len(mesh.loops)*32 + i*16) == (a, c, b, tri.material_index)

check_bulk()
mesh.uv_layers.remove(mesh.uv_layers.active)
check_bulk()
bl.unregister()
print("BLENDLINK SAFETY PASS", bpy.app.version_string, flush=True)
