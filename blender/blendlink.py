# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 Akiftest and contributors
bl_info = {
    "name": "BlendLink",
    "author": "Akiftest and contributors",
    "version": (0, 1, 0),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > BlendLink",
    "description": "Send live mesh edits to a local Unity Editor",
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


def geometry(mesh):
    # Corner vertices preserve seams, split normals and per-face materials.
    mesh.calc_loop_triangles()
    loops, tris = mesh.loops, mesh.loop_triangles
    slots = max(1, len(mesh.materials))
    if len(loops) > 2000000 or len(tris) > 2000000 or slots > 256:
        raise ValueError("Split this mesh into smaller objects: " + mesh.name)
    buf = bytearray(16 + VERTEX.size * len(loops) + FACE.size * len(tris))
    struct.pack_into("<4sIII", buf, 0, b"BLM1", len(loops), len(tris), slots)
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
        objects = [o for o in group.all_objects if o.type == 'MESH'
                   and not o.library and o.name in bpy.context.view_layer.objects]
        # A duplicate inherits custom properties. Give the original priority.
        objects.sort(key=lambda o: (self.owners.get(o.get(KEY)) != o.session_uid, o.session_uid))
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
            mats = [material(slot.material, self) for slot in slots]
            if not mats:
                mats.append(material(None, self))
            p, q, s = evaluated.matrix_world.decompose()
            rows.append(dict(id=key, name=obj.name, mesh=tag, materials=mats,
                             p=[p.x*unit, p.z*unit, p.y*unit],
                             q=[-q.x, -q.z, -q.y, q.w],
                             s=[s.x*unit, s.z*unit, s.y*unit]))
        rows.sort(key=lambda row: row["id"])
        if len(rows) > 10000:
            raise ValueError("Select a collection with at most 10,000 mesh objects.")
        packet = dict(version=1, source=self.source, objects=rows)
        signature = encode(packet)
        if force or signature != self.last:
            packet["revision"] = uuid.uuid4().hex
            raw = encode(packet)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("Scene metadata exceeds 16 MiB. Use a smaller collection.")
            atomic(self.folder / "scene.json", raw)
            self.last = signature
            self.written += 1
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
        if session.pending or time.monotonic() - session.last_poll > 0.75:
            count = session.send(bpy.context.evaluated_depsgraph_get())
            status = f"{count} meshes | Update {session.written}"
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
    del bpy.types.WindowManager.blendlink_textures
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
