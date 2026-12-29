# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with factory-startup Blender. Optionally pass a baseline add-on after --."""
import importlib.util
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
import time

import bpy

current = Path(__file__).resolve().parents[1] / "blender" / "blendlink.py"
paths = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
modules = []
for path in [*paths, current]:
    spec = importlib.util.spec_from_file_location("sender", path)
    bl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bl)
    modules.append(bl)

def measure(func, n):
    func()
    times = []
    for _ in range(n):
        start = time.perf_counter()
        func()
        times.append(time.perf_counter() - start)
    return round(median(times) * 1000, 3)

scene = bpy.context.scene
cube = bpy.context.object
group = bpy.data.collections.new("Benchmark")
scene.collection.children.link(group)
group.objects.link(cube)
for _ in range(499):
    group.objects.link(cube.copy())
bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=64)
sphere = bpy.context.object.data
graph = bpy.context.evaluated_depsgraph_get()
previous = None
for bl in modules:
    raw = bl.geometry(sphere)
    assert previous is None or raw == previous, "Mesh bytes changed"
    previous = raw
    with TemporaryDirectory() as temp:
        (Path(temp) / "blendlink-v1").touch()
        link = bl.Link(temp, scene, group)
        assert link.send(graph, True) == 500
        bpy.context.view_layer.update()
        def move():
            cube.location.x += 0.1
            bpy.context.view_layer.update()
            link.send(graph)
        print("BLENDLINK BENCHMARK", bl.bl_info["version"], "median ms",
              "sphere", len(sphere.loops), "corners", measure(lambda: bl.geometry(sphere), 11),
              "500 objects (move one)", measure(move, 31),
              "unchanged scan", measure(lambda: link.send(graph), 31), flush=True)
