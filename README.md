# BlendLink

Block out a platform in Blender, line it up with a jump in Unity, then keep modeling at the new location in Blender. No FBX export needed.

[**Download BlendLink 0.2.0**](https://github.com/Akiftest/BlendLink/releases/tag/v0.2.0) · [Test instructions](tests/README.md) · [Report an issue](https://github.com/Akiftest/BlendLink/issues)

BlendLink connects a Blender add-on to a Unity Editor window on the same computer. Blender sends live mesh edits to Unity. Turn on two-way transforms to move, rotate and scale linked objects from either editor. No server, account or network port is needed.

## Install

Download both named assets from [the release](https://github.com/Akiftest/BlendLink/releases/tag/v0.2.0). Keep the files compressed. GitHub's automatic source archives contain the development tree.

| Application | File | Steps |
| --- | --- | --- |
| Blender | [BlendLink-Blender-0.2.0.zip](https://github.com/Akiftest/BlendLink/releases/download/v0.2.0/BlendLink-Blender-0.2.0.zip) | **Edit → Preferences → Add-ons**. Open the top-right menu, choose **Install from Disk**, select the ZIP and enable **BlendLink**. |
| Unity | [com.akiftest.blendlink-0.2.0.tgz](https://github.com/Akiftest/BlendLink/releases/download/v0.2.0/com.akiftest.blendlink-0.2.0.tgz) | Open **Window → Package Manager**, then **+ → Install package from tarball**. Choose the TGZ and wait for compilation. |

For a Git-based Unity install, use **Install package from git URL** with the following URL.

```text
https://github.com/Akiftest/BlendLink.git?path=/unity#v0.2.0
```

**Upgrading from v0.1.0?** Save both scenes, stop the link and update both packages. Restart Blender after replacing the add-on. Keep existing IDs, the Unity root and generated assets. Start a new link with the same Blender scene and collection. If either side is still on v0.1.0, syncing continues from Blender to Unity only.

## Make your first edit

1. Start in an empty Unity scene, outside Play Mode. Choose **Tools → BlendLink**. For a platform level, turn on **Generate box colliders** before connecting.
2. Click **Start new link and copy path**. Leave the window open.
3. In Blender, put one cube in a collection. Press **N** in the 3D Viewport, open **BlendLink**, choose that collection and click **Connect from Clipboard**. An empty collection selector sends all local meshes in the active view layer.
4. Move the cube along Blender Z. Its linked GameObject moves along Unity Y. Enter Edit Mode, stretch the cube, then return to Object Mode to see evaluated modifiers.
5. Attach a gameplay script in Unity. Rename the cube in Blender. The same GameObject keeps the script.
6. Save both the Blender file and the Unity scene. The Blender scene and linked objects receive persistent `_blendlink_id` custom properties. The Unity marker stores the matching IDs.

**Try a small collection first.** BlendLink creates its own root. It won't adopt an existing FBX import by name. Keep a checkpoint before using a production scene. Use one Blender source per link and one collection scope per source scene. Changing the scope can deactivate objects outside it.

## Place objects in either editor

**Two-way transforms are off by default.** In Unity, open **Tools → BlendLink** and check **Send Unity transforms to Blender**. In Blender, leave **Allow Unity transforms** on in the BlendLink sidebar. Keep both editors open and Blender objects in Object Mode. Select a linked child in Unity and move it one unit along Y. With the default Blender unit scale, it moves one unit along Z in Blender.

- **Go back to one-way sync** by clearing the Unity checkbox. Blender can also block incoming edits by clearing **Allow Unity transforms**. Enabling the feature starts tracking new changes from the current placement. It will not send old placements as a batch.
- **Make an exception** by enabling **Keep Unity Transform** on an object's **Blend Link Object** component before moving it. That placement stays in Unity in both modes. Its mesh and materials still update. Turn it off and use **Resend All** to restore Blender's placement.
- **Move the whole level locally** by moving the Unity root. Only local transforms of directly linked children can travel back. Unity-only objects, the root, archived objects and reparented children are excluded from the return path.
- **During a drag**, one change is in flight at a time. The latest placement follows the reply. If both editors change the same transform before Blender accepts it, Blender's placement wins. Edits to different objects can continue.
- **Protected objects** include Blender meshes in Edit Mode, linked data, overrides, animation data, constraints, delta transforms or transform locks. Zero or near-zero scales, unsupported parenting and local shear are skipped. A skipped placement returns to Blender's value.

Save your work before connecting. Incoming changes are applied directly without a shared Undo history. Save the .blend file after positioning objects from Unity.

## What updates

| Blender edit | Unity result |
| --- | --- |
| Translate, rotate or scale | Local transform below a common root, using the Blender world transform and scene unit scale |
| Move vertices or extrude | Live edit cage, with mesh modifiers applied on return to Object Mode |
| Change geometry | Mesh updated in place with normals, active UV layer, material slots and triangle winding conversion |
| Duplicate, rename or remove | New ID for the duplicate, same ID on rename, inactive original on removal |
| Change a basic material | Opaque base color, metallic, roughness converted to smoothness, optional PNG or JPEG wired directly to Principled Base Color |
| Resize a mesh with generated boxes enabled | BlendLink's own BoxCollider follows the mesh bounds. Existing custom colliders are left alone |

Blender controls linked names and meshes. Transforms follow the settings above. Keep linked objects directly under the generated root. Existing gameplay components stay on the object. To keep custom Unity materials, enable **Keep Unity Materials** on its Blend Link Object component before replacing the assigned materials.

## Stop, reconnect and recover

- **Pause** holds the Unity side. **Resume** picks up the latest snapshot. **Stop** leaves the current objects and generated assets in place. **Disconnect** on the Blender side stops sending.
- Entering Play Mode stops the receiver. After returning to Edit Mode, choose **Resume previous link** or start a new link and reconnect from Blender. A new path still matches objects through their saved IDs.
- **Resend All** refreshes the Blender export cache. For a missing object, check the view layer, collection and local mesh type. For a disappeared object, check inactive children under the BlendLink root.
- Avoid duplicating a linked GameObject inside Unity without removing its copied BlendLink marker. Duplicating from Blender gives the copy a distinct ID.
- Generated meshes, images and materials live under `Assets/BlendLink/<source-id>/`. Commit these, their metadata, the Unity package and the scene. Generated assets can be shared by scenes linked to the same Blender source. Old material and image assets are retained, so check references before cleaning them up.
- Temporary exchanges live in `Library/BlendLink/`. Geometry and images are content-addressed, and the scene manifest is replaced atomically. Only connect to a local folder you trust. Stop both sides before clearing stale exchange folders.

## Scope and testing

Tested on Windows with Blender **5.2.2 LTS** and **5.3.0**, and Unity **6000.6.3f1** using the Built-in Render Pipeline. Both Blender versions passed the eight-step forward replay and the eleven-step live transform test with Unity. The new receiver also replayed v0.1.0 snapshots. See [how to reproduce](tests/README.md). GitHub Actions validates packaging separately.

- This release is for static meshes in Unity Edit Mode. Only position, rotation and scale travel back to Blender. Mesh edits, object creation, removal, renames and materials flow from Blender to Unity. Rigs, animation clips, cameras, lights, arbitrary shader graphs and baked lighting are outside the current scope.
- Hierarchies are flattened below the root. Sheared transforms and instanced geometry may need to be applied or realized in Blender. Edit Mode previews the cage and approximates split normals.
- The material reader uses the first Principled BSDF. It cannot bake procedural textures. Use **Keep Unity Materials** for custom shaders. Other render pipelines have not been tested.
- Large edits can stall either editor. The sender checks for changes about every 80 ms. Transfer time depends on geometry size and editor load. Limits include 10,000 objects, 2 million mesh corners or triangles per object, 256 material slots, 32 MiB per image, 16 MiB per manifest and 256 MiB of distinct changed mesh files per update.
- The receiver marks scenes dirty. Live changes are not an Undo transaction. Removing a mesh deactivates the linked object and keeps its components so restoring it with the same ID can reactivate it.

## Performance

Blender 5.3.0 on Windows, median of three benchmark runs. Times cover the indicated Blender operation only. Editor scheduling, file transfer to Unity and Unity rendering can add latency.

| Operation | v0.1.0 | v0.2.0 |
| --- | ---: | ---: |
| Pack a 32,512-corner sphere in Object Mode | 120.74 ms | 7.48 ms |
| Move one cube and send a 500-object snapshot | 21.96 ms | 12.69 ms |
| Scan 500 unchanged objects | 17.72 ms | 6.83 ms |

The new exporter reads mesh data in bulk with Blender's bundled NumPy, evaluates shared materials once per snapshot and skips JSON encoding for unchanged scenes. Unity sends only changed transforms. [Reproduce the benchmark](tests/README.md#performance).

## Development

Run `python tools/package.py` with Python 3.11 or newer to build and validate both installers in `dist/`. No external Python modules are required for packaging. To report a problem, include Blender and Unity versions, the render pipeline, the operation you performed and the first error. Small synthetic examples are welcome.

The [Blender add-on](blender/COPYING) is GPL-3.0-or-later. The [Unity package](unity/LICENSE.md) is MIT licensed. This is an independent community project.
