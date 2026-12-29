# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in a factory-startup Blender process only. Pass a scratch directory after --."""
from pathlib import Path
import json
import struct
import sys
import time

import bpy
import bmesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import blendlink as bl

out = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
out.mkdir(exist_ok=True, parents=True)
(out / "blendlink-v1").touch()
bl.register()
scene = bpy.context.scene
obj = bpy.context.object
obj.name = "Balcony"
obj.location = (1, 2, 3)
obj.rotation_euler.z = 0.35
obj.scale = (2, 3, 4)
obj.data.materials.clear()
mat = bpy.data.materials.new("Blue")
if mat.node_tree is None:
    mat.use_nodes = True
bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
bsdf.inputs["Base Color"].default_value = (0.1, 0.3, 0.6, 1.0)
bsdf.inputs["Metallic"].default_value = 0.25
obj.data.materials.append(mat)
group = bpy.data.collections.new("Test group")
scene.collection.children.link(group)
group.objects.link(obj)
bpy.context.view_layer.update()
bl.session = bl.Link(str(out), scene, group)
live = "--live" in sys.argv
if live:
    print("Waiting for the Unity test...", flush=True)


def capture(step):
    bpy.context.view_layer.update()
    assert bl.tick() is not None, bl.message
    raw = (out / "scene.json").read_bytes()
    (out / (step + ".json")).write_bytes(raw)
    data = json.loads(raw)
    print(step, len(data["objects"]), data["revision"], flush=True)
    if live:
        end = time.monotonic() + 120
        while time.monotonic() < end:
            if (out / (data["revision"] + ".ack")).exists():
                break
            time.sleep(0.05)
        else:
            raise TimeoutError("No Unity acknowledgment for " + step)
    return data["objects"]


first, = capture("01")
assert first["p"] == [1, 3, 2] and first["s"] == [2, 4, 3]
assert first["q"][1] < 0
obj.location.x = 5
obj.name = "Platform"
second, = capture("02")
assert second["id"] == first["id"] and first["mesh"] == second["mesh"]
assert second["p"][0] == 5 and second["name"] == "Platform"
assert len(list(out.glob("*.blm"))) >= 1
bpy.ops.object.mode_set(mode='EDIT')
bm = bmesh.from_edit_mesh(obj.data)
for v in bm.verts:
    v.co.x *= 1.5
bmesh.update_edit_mesh(obj.data)
third, = capture("03")
assert third["mesh"] != second["mesh"], "Edit mode mesh was stale"
edited = (out / (third["mesh"] + ".blm")).read_bytes()
assert struct.unpack_from("<I", edited, 4)[0] == 24, "Edit Mode did not export cube corners"
assert abs(max(struct.unpack_from("<f", edited, 16 + i*32)[0] for i in range(24)) - 1.5) < 0.001
bpy.ops.object.mode_set(mode='OBJECT')
bevel = obj.modifiers.new("Round edges", 'BEVEL')
bevel.width = 0.12
bevel.segments = 2
bsdf.inputs["Metallic"].default_value = 0.75
fourth, = capture("04")
assert fourth["mesh"] != third["mesh"]
assert fourth["materials"][0]["metallic"] == 0.75
other = obj.copy()
other.data = obj.data.copy()
other.name = "Twin"
group.objects.link(other)
pair = capture("05")
assert len({item["id"] for item in pair}) == 2
assert next(i for i in pair if i["name"] == "Platform")["id"] == first["id"]
group.objects.unlink(other)
sixth, = capture("06")
assert sixth["id"] == first["id"]
group.objects.link(other)
image = bpy.data.images.new("Test", width=4, height=4)
image.filepath_raw = str(out / "color.png")
image.file_format = 'PNG'
image.save()
bpy.data.images.remove(image)
image = bpy.data.images.load(str(out / "color.png"))
node = mat.node_tree.nodes.new("ShaderNodeTexImage")
node.image = image
mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
seventh = capture("07")
assert len(seventh) == 2
assert seventh[0]["materials"][0]["texture"].endswith(".png")
assert (out / seventh[0]["materials"][0]["texture"]).is_file()
bpy.data.objects.remove(other, do_unlink=True)
last, = capture("08")
assert last["id"] == first["id"]
count = bl.session.written
bl.session.send(bpy.context.evaluated_depsgraph_get())
assert bl.session.written == count
bl.unregister()
print("BLENDLINK BLENDER PASS", bpy.app.version_string, flush=True)
