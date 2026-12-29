# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with --factory-startup and a fresh exchange folder after --."""
from pathlib import Path
import sys
import time
import math
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import blendlink as bl

out = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
out.mkdir(exist_ok=True, parents=True)
(out / "blendlink-v1").touch()
bl.register()
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 0.5
cube = bpy.context.object
cube.name = "Platform"
locked = cube.copy()
locked.name = "Locked"
scene.collection.objects.link(locked)
locked.lock_location[0] = True
parent = bpy.data.objects.new("Layout", None)
scene.collection.objects.link(parent)
parent.location.x = 4
cube.parent = parent
cube.location.x = 2
bpy.context.view_layer.update()
bl.session = bl.Link(str(out), scene)

def step(n):
    bpy.context.view_layer.update()
    assert bl.tick() is not None, bl.message
    print("STEP", n, bl.message, list(cube.matrix_world.translation), flush=True)
    (out / f"ready{n}").touch()
    end = time.monotonic() + 120
    while not (out / f"done{n}").exists():
        if time.monotonic() > end:
            raise TimeoutError(f"No Unity reply for {n}")
        time.sleep(0.02)

step(1)
step(2)
assert (cube.matrix_world.translation - bl.Vector((8, 12, 10))).length < 0.0001
assert (cube.scale - bl.Vector((2, 6, 4))).length < 0.0001
assert abs(cube.rotation_euler.z + math.pi/2) < 0.0001
assert locked.location.length == 0 and bl.session.rejected == 1
step(3)
assert abs(cube.matrix_world.translation.x - 14) < 0.0001
previous = bl.session.written
for _ in range(10):
    assert bl.tick() is not None
assert bl.session.written == previous, "Feedback loop"
cube.location.x = 12
step(4)
assert cube.matrix_world.translation.x == 16
cube.location.x = 14
step(5)
assert cube.matrix_world.translation.x == 18
bpy.context.window_manager.blendlink_allow = False
step(6)
bpy.context.window_manager.blendlink_allow = True
step(7)
# A concurrent edit of the same object wins over the queued Unity position.
cube.location.x = 16
step(8)
assert cube.matrix_world.translation.x == 20
# A change to a different object must preserve the queued placement.
locked.location.y = 4
step(9)
step(10)
assert cube.matrix_world.translation.x == 30
step(11)
assert cube.matrix_world.translation.x == 30
bl.unregister()
print("BLENDLINK ROUNDTRIP PASS", bpy.app.version_string, flush=True)
