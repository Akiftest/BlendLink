# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 Akiftest and contributors
bl_info = {
    "name": "BlendLink",
    "author": "Akiftest and contributors",
    "version": (0, 2, 0),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > BlendLink",
    "description": "Live Unity mesh updates and optional two-way transform editing",
    "category": "Import-Export",
}

import hashlib
import json
import os
from pathlib import Path
import re
import struct
import time
import uuid

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from bpy.app.handlers import persistent

KEY = "_blendlink_id"
ID = re.compile(r"[0-9a-f]{32}")
VERTEX = struct.Struct("<8f")
FACE = struct.Struct("<4I")
session = None
message = "Copy a link from Tools > BlendLink in Unity."


def atomic(path, data):
    tmp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def encode(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


def identify(item):
    value = item.get(KEY)
    if not isinstance(value, str) or not ID.fullmatch(value):
        value = uuid.uuid4().hex
        item[KEY] = value
    return value


def store(folder, raw, suffix):
    tag = hashlib.blake2b(raw, digest_size=16).hexdigest()
    dest = folder / (tag + suffix)
    if not dest.exists():
        atomic(dest, raw)
    return tag


def bulk_geometry(mesh, buf, count, triangles, slots):
    # Read contiguous RNA buffers and pack directly into the existing BLM1 layout.
    def read(collection, name, size, dtype=np.float32):
        values = np.empty(len(collection) * size, dtype=dtype)
        collection.foreach_get(name, values)
        return values.reshape((-1, size))

    vertices = np.frombuffer(buf, dtype="<f4", offset=16, count=count*8).reshape((-1, 8))
    indices = read(mesh.loops, "vertex_index", 1, np.int32).ravel()
    coords = read(mesh.vertices, "co", 3)
    vertices[:, :3] = coords[indices][:, (0, 2, 1)]
    vertices[:, 3:6] = read(mesh.corner_normals, "vector", 3)[:, (0, 2, 1)]
    uv = mesh.uv_layers.active
    if uv:
        vertices[:, 6:] = read(uv.data, "uv", 2)
    faces = np.frombuffer(buf, dtype="<u4", offset=16 + count*32).reshape((-1, 4))
    faces[:, :3] = read(triangles, "loops", 3, np.int32)[:, (0, 2, 1)]
    if slots > 1:
        faces[:, 3] = np.minimum(read(triangles, "material_index", 1, np.int32).ravel(), slots-1)
    return buf


def geometry(mesh):
    # Corner vertices preserve seams, split normals and per-face materials.
    mesh.calc_loop_triangles()
    loops, tris = mesh.loops, mesh.loop_triangles
    slots = max(1, len(mesh.materials))
    if len(loops) > 2000000 or len(tris) > 2000000 or slots > 256:
        raise ValueError("Split this mesh into smaller objects: " + mesh.name)
    buf = bytearray(16 + VERTEX.size * len(loops) + FACE.size * len(tris))
    struct.pack_into("<4sIII", buf, 0, b"BLM1", len(loops), len(tris), slots)
    if len(loops) >= 128:
        return bulk_geometry(mesh, buf, len(loops), tris, slots)
    uv = mesh.uv_layers.active
    normals = mesh.corner_normals
    off = 16
    for i, loop in enumerate(loops):
        x, y, z = mesh.vertices[loop.vertex_index].co
        nx, ny, nz = normals[i].vector
        u, v = uv.data[i].uv if uv else (0, 0)
        VERTEX.pack_into(buf, off, x, z, y, nx, nz, ny, u, v)
        off += VERTEX.size
    for tri in tris:
        a, b, c = tri.loops
        FACE.pack_into(buf, off, a, c, b, min(tri.material_index, slots - 1))
        off += FACE.size
    return buf


def edit_geometry(mesh):
    # Read the live edit cage directly. The evaluated mesh may be stale or empty.
    bm = bmesh.from_edit_mesh(mesh)
    triangles = bm.calc_loop_triangles()
    count = sum(len(face.loops) for face in bm.faces)
    slots = max(1, len(mesh.materials))
    if count > 2000000 or len(triangles) > 2000000 or slots > 256:
        raise ValueError("Split this mesh into smaller objects: " + mesh.name)
    buf = bytearray(16 + count * 32 + len(triangles) * 16)
    struct.pack_into("<4sIII", buf, 0, b"BLM1", count, len(triangles), slots)
    uv = bm.loops.layers.uv.active
    lookup = {}
    off = 16
    for face in bm.faces:
        for loop in face.loops:
            lookup[loop] = len(lookup)
            x, y, z = loop.vert.co
            nx, ny, nz = loop.vert.normal if face.smooth else face.normal
            u, v = loop[uv].uv if uv else (0, 0)
            VERTEX.pack_into(buf, off, x, z, y, nx, nz, ny, u, v)
            off += 32
    for a, b, c in triangles:
        FACE.pack_into(buf, off, lookup[a], lookup[c], lookup[b], min(a.face.material_index, slots-1))
        off += 16
    return buf


def material(mat, link):
    color = list(mat.diffuse_color) if mat else [0.65, 0.65, 0.65, 1.0]
    metallic = mat.metallic if mat else 0.0
    rough = mat.roughness if mat else 0.5
    tex = ""
    if mat and mat.node_tree:
        node = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if node:
            base = node.inputs["Base Color"]
            color = list(base.default_value)
            metallic = node.inputs["Metallic"].default_value
            rough = node.inputs["Roughness"].default_value
            if base.is_linked and link.textures:
                origin = base.links[0].from_node
                if origin.type == 'TEX_IMAGE' and origin.image:
                    tex = link.copy_image(origin.image)
                    if tex:
                        color = [1.0] * 4
    data = dict(color=color, metallic=metallic, roughness=rough, texture=tex)
    data["key"] = hashlib.blake2b(encode(data), digest_size=16).hexdigest()
    return data


def decode_transform(row, unit):
    def numbers(name, size):
        values = row.get(name)
        if not isinstance(values, list) or len(values) != size or not all(
                type(v) in (float, int) and -1e12 <= v <= 1e12 for v in values):
            raise ValueError("Invalid Unity transform")
        return values

    x, z, y = numbers("p", 3)
    i, k, j, w = numbers("q", 4)
    a, c, b = numbers("s", 3)
    if abs(i*i + j*j + k*k + w*w - 1) > 0.002:
        raise ValueError("Invalid Unity rotation")
    if min(abs(a), abs(b), abs(c)) < 1e-8:
        return None
    return Matrix.LocRotScale(Vector((x, y, z)) / unit,
                              Quaternion((w, -i, -j, -k)).normalized(),
                              Vector((a, b, c)) / unit)


def depth(obj):
    count = 0
    while obj.parent:
        count += 1
        obj = obj.parent
    return count


def editable(obj):
    return (obj.type == 'MESH' and obj.mode == 'OBJECT' and not obj.library
            and not obj.override_library and not obj.constraints and not obj.animation_data
            and (not obj.parent or obj.parent_type == 'OBJECT')
            and not any(obj.lock_location) and not any(obj.lock_rotation)
            and not any(obj.lock_scale) and not (obj.lock_rotations_4d and obj.lock_rotation_w)
            and not any(obj.delta_location) and not any(obj.delta_rotation_euler)
            and tuple(obj.delta_scale) == (1, 1, 1)
            and tuple(obj.delta_rotation_quaternion) == (1, 0, 0, 0))


class Link:
    def __init__(self, folder, scene, collection=None, textures=True):
        self.folder = Path(folder.strip().strip('"')).resolve()
        if not (self.folder / "blendlink-v1").is_file():
            raise ValueError("Copy the folder path from Unity's BlendLink window first.")
        self.scene = scene
        self.source = identify(scene)
        self.collection = collection
        self.textures = textures
        self.cache = {}
        self.images = {}
        self.owners = {}
        self.names = {}
        self.unit = 1.0
        self.revision = None
        self.allow = getattr(bpy.context.window_manager, 'blendlink_allow', True)
        self.reply = ""
        self.rejected = 0
        self.dirty = set()
        self.pending = True
        self.all_dirty = True
        self.last = None
        self.last_poll = 0
        self.written = 0
        self.skipped = set()

    def copy_image(self, image):
        if image.source != 'FILE':
            self.skipped.add(image.name)
            return ""
        packed = image.packed_file
        try:
            path = Path(bpy.path.abspath(image.filepath, library=image.library))
            size = packed.size if packed else path.stat().st_size
            if size > 32 * 1024 * 1024:
                raise ValueError("Image too large")
            stamp = (image.session_uid, str(path), size, 0 if packed else path.stat().st_mtime_ns)
            if stamp not in self.images:
                raw = packed.data if packed else path.read_bytes()
                if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                    ext = ".png"
                elif raw.startswith(b"\xff\xd8\xff"):
                    ext = ".jpg"
                else:
                    raise ValueError("Use PNG or JPEG")
                self.images[stamp] = store(self.folder, raw, ext) + ext
            return self.images[stamp]
        except (OSError, ValueError):
            self.skipped.add(image.name)
            return ""

    def receive(self):
        """Consume only transforms based on our current snapshot, once per token."""
        if not self.allow or not self.revision:
            return False
        path = self.folder / "transforms.json"
        try:
            with path.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                if size > 8 * 1024 * 1024:
                    raise ValueError("Unity transform request exceeds 8 MiB")
                raw = stream.read(size)
        except FileNotFoundError:
            return False
        packet = json.loads(raw)
        if not isinstance(packet, dict) or packet.get("version") != 1 or (
                packet.get("source") != self.source or packet.get("revision") != self.revision):
            return False
        token = packet.get("token")
        if not isinstance(token, str) or not ID.fullmatch(token) or token == self.reply:
            return False
        entries = packet.get("changes")
        if not isinstance(entries, list) or not 1 <= len(entries) <= 10000:
            raise ValueError("Invalid Unity change count")
        # Validate the entire batch before touching any Blender data.
        desired = {}
        for row in entries:
            key = row.get("id") if isinstance(row, dict) else None
            if not isinstance(key, str) or not ID.fullmatch(key) or key in desired:
                raise ValueError("Invalid Unity object ID")
            desired[key] = decode_transform(row, self.unit)

        layer = bpy.context.view_layer
        group = self.collection or self.scene.collection
        targets = {}
        for key in desired:
            obj = layer.objects.get(self.names.get(key, ""))
            if (obj and obj.get(KEY) == key and obj.session_uid == self.owners.get(key)
                    and obj.name in group.all_objects and editable(obj)):
                targets[obj] = desired[key]

        # Apply parents first. Refuse singular or sheared local matrices.
        accepted = 0
        level = None
        for obj in sorted(targets, key=depth):
            current = depth(obj)
            if level is not None and current > level:
                layer.update()
            level = current
            goal = targets[obj]
            if goal is None:
                continue
            if obj.parent:
                parent = obj.parent.matrix_world @ obj.matrix_parent_inverse
                try:
                    goal = parent.inverted() @ goal
                except ValueError:
                    continue
            rebuilt = Matrix.LocRotScale(*goal.decompose())
            if any(abs(a - b) > 1e-5 * max(1.0, abs(a))
                   for row, other in zip(goal, rebuilt) for a, b in zip(row, other)):
                continue
            obj.matrix_basis = goal
            accepted += 1
        if accepted:
            layer.update()
        self.reply = token
        self.rejected = len(desired) - accepted
        self.pending = True
        return True

    def changes(self, graph):
        self.pending = True
        for update in graph.updates:
            item = update.id.original
            if isinstance(item, bpy.types.Mesh):
                self.dirty.add(item.session_uid)
            elif isinstance(item, bpy.types.Object) and update.is_updated_geometry:
                self.dirty.add(item.session_uid)
            elif isinstance(item, (bpy.types.Image, bpy.types.Material, bpy.types.NodeTree)):
                self.images.clear()
                self.all_dirty = True

    def send(self, graph, force=False):
        if force:
            self.images.clear()
        self.skipped.clear()
        scene = self.scene
        group = self.collection or scene.collection
        visible = bpy.context.view_layer.objects
        objects = [o for o in group.all_objects if o.type == 'MESH'
                   and not o.library and o.name in visible]
        # A duplicate inherits custom properties. Give the original priority.
        objects.sort(key=lambda o: (self.owners.get(o.get(KEY)) != o.session_uid, o.session_uid))
        # A shared material need only be evaluated once per snapshot.
        surfaces = {}

        def surface(mat):
            if mat not in surfaces:
                surfaces[mat] = material(mat, self)
            return surfaces[mat]

        names = {}
        seen = set()
        rows = []
        updated = {}
        unit = scene.unit_settings.scale_length if scene.unit_settings.system != 'NONE' else 1.0
        for obj in objects:
            key = identify(obj)
            if key in seen:
                key = uuid.uuid4().hex
                obj[KEY] = key
            seen.add(key)
            names[key] = obj.name
            self.owners[key] = obj.session_uid
            evaluated = obj.evaluated_get(graph)
            mesh = evaluated.data
            if force or self.all_dirty or key not in self.cache or (
                    obj.session_uid in self.dirty or obj.data.session_uid in self.dirty):
                if obj.mode == 'EDIT':
                    tag = store(self.folder, edit_geometry(obj.data), ".blm")
                else:
                    tag = store(self.folder, geometry(mesh), ".blm")
            else:
                tag = self.cache[key]
            updated[key] = tag
            slots = obj.material_slots if obj.mode == 'EDIT' else evaluated.material_slots
            mats = [surface(slot.material) for slot in slots]
            if not mats:
                mats.append(surface(None))
            p, q, s = evaluated.matrix_world.decompose()
            rows.append(dict(id=key, name=obj.name, mesh=tag, materials=mats,
                             p=[p.x*unit, p.z*unit, p.y*unit],
                             q=[-q.x, -q.z, -q.y, q.w],
                             s=[s.x*unit, s.z*unit, s.y*unit]))
        rows.sort(key=lambda row: row["id"])
        if len(rows) > 10000:
            raise ValueError("Select a collection with at most 10,000 mesh objects.")
        packet = dict(version=1, source=self.source, objects=rows,
                      acceptsTransforms=self.allow, reply=self.reply, rejected=self.rejected)
        if force or packet != self.last:
            revision = uuid.uuid4().hex
            raw = encode(dict(revision=revision, **packet))
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("Scene metadata exceeds 16 MiB. Use a smaller collection.")
            atomic(self.folder / "scene.json", raw)
            self.revision = revision
            self.last = packet
            self.written += 1
        self.names = names
        self.unit = unit
        self.cache = updated
        self.pending = self.all_dirty = False
        self.dirty.clear()
        self.last_poll = time.monotonic()
        return len(rows)


def repaint():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


@persistent
def refresh(scene, graph):
    if session and scene == session.scene:
        session.changes(graph)


@persistent
def invalidate(*args):
    if session:
        session.all_dirty = session.pending = True


def tick():
    global session, message
    if not session:
        return None
    try:
        if bpy.context.scene != session.scene:
            raise ValueError("Scene changed. Connect again.")
        allow = bpy.context.window_manager.blendlink_allow
        if session.allow != allow:
            session.allow = allow
            session.pending = True
        count = None
        # Publish Blender edits before checking the base revision of a Unity edit.
        if session.pending or time.monotonic() - session.last_poll > 0.75:
            count = session.send(bpy.context.evaluated_depsgraph_get())
        if session.receive():
            count = session.send(bpy.context.evaluated_depsgraph_get())
        if count is not None:
            status = f"{count} meshes | Update {session.written}"
            if session.rejected:
                status += f" | {session.rejected} protected"
            if session.skipped:
                status += f" | {len(session.skipped)} skipped images"
            if status != message:
                message = status
                repaint()
    except PermissionError:
        session.pending = True
        message = "Folder busy. Retrying..."
        return 0.4
    except Exception as exc:
        session = None
        message = str(exc)
        repaint()
        return None
    return 0.08


@persistent
def disconnect(*args):
    global session, message
    session = None
    message = "Disconnected"
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)


class BLENDLINK_OT_connect(bpy.types.Operator):
    bl_idname = "blendlink.connect"
    bl_label = "Connect from Clipboard"
    bl_description = "Use the link path copied in Unity. Adds persistent IDs to local mesh objects"

    def execute(self, context):
        global session, message
        wm = context.window_manager
        try:
            link = Link(wm.clipboard, context.scene, wm.blendlink_collection, wm.blendlink_textures)
            count = link.send(context.evaluated_depsgraph_get(), True)
            session = link
            message = f"Connected | {count} meshes"
            if not bpy.app.timers.is_registered(tick):
                bpy.app.timers.register(tick, first_interval=0.08)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class BLENDLINK_OT_send(bpy.types.Operator):
    bl_idname = "blendlink.send"
    bl_label = "Resend All"

    def execute(self, context):
        if session:
            session.all_dirty = session.pending = True
            session.images.clear()
            session.last = None
        return {'FINISHED'}


class BLENDLINK_OT_disconnect(bpy.types.Operator):
    bl_idname = "blendlink.disconnect"
    bl_label = "Disconnect"

    def execute(self, context):
        disconnect()
        return {'FINISHED'}


class BLENDLINK_PT_panel(bpy.types.Panel):
    bl_label = "BlendLink"
    bl_idname = "BLENDLINK_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "BlendLink"

    def draw(self, context):
        layout = self.layout
        wm = context.window_manager
        layout.prop(wm, "blendlink_allow")
        if session:
            layout.label(text="Live to Unity", icon='LINKED')
            layout.label(text=message)
            layout.operator("blendlink.send", icon='FILE_REFRESH')
            layout.operator("blendlink.disconnect", icon='UNLINKED')
        else:
            layout.label(text="Unity > Tools > BlendLink")
            layout.label(text="Start the link and copy its path.")
            layout.prop(wm, "blendlink_collection")
            layout.prop(wm, "blendlink_textures")
            layout.label(text="Empty collection field sends all meshes.")
            layout.operator("blendlink.connect", icon='LINKED')
            if message != "Disconnected":
                layout.label(text=message)


classes = (BLENDLINK_OT_connect, BLENDLINK_OT_send, BLENDLINK_OT_disconnect, BLENDLINK_PT_panel)
hooks = [(bpy.app.handlers.depsgraph_update_post, refresh),
         (bpy.app.handlers.undo_post, invalidate), (bpy.app.handlers.redo_post, invalidate),
         (bpy.app.handlers.load_pre, disconnect)]


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.blendlink_collection = bpy.props.PointerProperty(
        name="Collection", type=bpy.types.Collection)
    bpy.types.WindowManager.blendlink_allow = bpy.props.BoolProperty(
        name="Allow Unity transforms", default=True,
        description="Accept moves, rotations and scale when enabled in the linked Unity editor")
    bpy.types.WindowManager.blendlink_textures = bpy.props.BoolProperty(
        name="Send base color images", default=True)
    for handlers, fn in hooks:
        if fn not in handlers:
            handlers.append(fn)


def unregister():
    disconnect()
    for handlers, fn in hooks:
        if fn in handlers:
            handlers.remove(fn)
    del bpy.types.WindowManager.blendlink_collection
    del bpy.types.WindowManager.blendlink_allow
    del bpy.types.WindowManager.blendlink_textures
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
